"""Text embeddings for retrieval (DESIGN §3 chat agent): fastembed with bge-small-en (384 dims).

News and filings are embedded once, after the ETL stores them (`embed_missing`), so the chat agent
can rank stored items by meaning. The model loads lazily (about 130 MB) on first use and never in
tests (`EMBED_ENABLED=false`; tests pass a fake embedder). Any failure here only degrades the chat
agent to keyword search; it never fails an ETL run.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Sequence
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import EMBED_DIM, Filing, NewsItem

log = logging.getLogger(__name__)

BATCH = 64
MAX_CHARS = 600  # headlines + summaries are short; filings are capped


class Embedder(Protocol):
    """Anything that turns texts into unit-length vectors of `EMBED_DIM` floats."""

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class FastEmbedder:
    """fastembed's ONNX bge-small-en, loaded on first use (thread-safe)."""

    def __init__(self, model: str) -> None:
        self.model_name = model
        self._model = None
        self._lock = threading.Lock()

    def _load(self):  # noqa: ANN202 - fastembed type
        with self._lock:
            if self._model is None:
                os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
                from fastembed import TextEmbedding

                self._model = TextEmbedding(self.model_name, threads=1)
        return self._model

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        model = self._load()
        return [[float(x) for x in v] for v in model.embed(list(texts), batch_size=BATCH)]


_default: Embedder | None = None


def get_embedder() -> Embedder | None:
    """The process-wide embedder, or None when embeddings are switched off."""
    global _default
    settings = get_settings()
    if not settings.embed_enabled:
        return None
    if _default is None:
        _default = FastEmbedder(settings.embed_model)
    return _default


def news_text(n: NewsItem) -> str:
    """What gets embedded for a headline: title plus summary (when it adds something)."""
    summary = (n.summary or "").strip()
    text = n.title if not summary or summary.lower().startswith(n.title.lower()[:40]) else (
        f"{n.title}. {summary}")
    return f"{n.ticker}: {text}"[:MAX_CHARS]


def filing_text(f: Filing) -> str:
    """What gets embedded for an NSE announcement: subject plus details."""
    return f"{f.ticker}: {f.subject}. {f.details or ''}".strip()[:MAX_CHARS]


def embed_missing(s: Session, embedder: Embedder | None = None, limit: int = 5000) -> dict[str, int]:
    """Embed stored news and filings that have no vector yet. Idempotent (rule 7)."""
    embedder = embedder if embedder is not None else get_embedder()
    if embedder is None:
        return {"news": 0, "filings": 0, "skipped": 1}
    counts = {"news": 0, "filings": 0}
    for model, key, text_fn in ((NewsItem, "news", news_text), (Filing, "filings", filing_text)):
        rows = list(s.scalars(select(model).where(model.embedding.is_(None)).limit(limit)))
        for i in range(0, len(rows), BATCH):
            chunk = rows[i:i + BATCH]
            vectors = embedder.embed([text_fn(r) for r in chunk])
            for r, v in zip(chunk, vectors, strict=True):
                if len(v) != EMBED_DIM:
                    raise ValueError(f"embedding has {len(v)} dims, expected {EMBED_DIM}")
                r.embedding = v
            counts[key] += len(chunk)
            s.flush()
    return counts


def embed_query(text: str, embedder: Embedder | None = None) -> list[float] | None:
    """One question's vector, or None when embeddings are unavailable (keyword fallback)."""
    embedder = embedder if embedder is not None else get_embedder()
    if embedder is None:
        return None
    try:
        return embedder.embed([text[:MAX_CHARS]])[0]
    except Exception:  # noqa: BLE001 - chat falls back to keyword search
        log.exception("query embedding failed")
        return None
