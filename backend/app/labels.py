"""Hand labels for the evaluation set (DESIGN §11 labelling protocol).

The owner labels one stored headline or NSE announcement at a time on the dashboard's Label page,
blind to what the model said. The first 30 labels form the dev set (for prompt and model choices,
DESIGN §11 rule 4); every later label is in the frozen test set. Re-labelling an item updates it
and keeps its split.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.schemas import EventType, Impact, Signal
from app.calendar import IST
from app.db.models import Filing, Label, NewsItem, Watchlist
from app.timeutil import utcnow

DEV_SET_SIZE = 30
ItemType = Literal["news", "filing"]


class LabelIn(BaseModel):
    """One label from the Label page."""

    item_type: ItemType
    item_id: str
    true_signal: Signal
    impact: Impact
    event_type: EventType | None = None
    note: str | None = None

    @field_validator("note")
    @classmethod
    def _short(cls, v: str | None) -> str | None:
        return v[:500] if v else v


def _labelled_ids(s: Session, item_type: str) -> Any:
    return select(Label.item_id).where(Label.item_type == item_type)


def next_item(s: Session, item_type: ItemType, mode: str,
              skip: list[str] | None = None) -> dict[str, Any] | None:
    """An unlabelled stored item, in a stable pseudo-random order (not newest first, so the set
    covers many days and tickers). Only what a human needs: no model output (blind labelling)."""
    demo = mode == "demo"
    if item_type == "news":
        q = (select(NewsItem, Watchlist.name).join(Watchlist, Watchlist.symbol == NewsItem.ticker)
             .where(Watchlist.is_demo.is_(demo),
                    NewsItem.url_hash.notin_(_labelled_ids(s, "news")),
                    NewsItem.url_hash.notin_(skip or [""]))
             .order_by(func.md5(NewsItem.url_hash)).limit(1))
        row = s.execute(q).first()
        if row is None:
            return None
        n, name = row
        return {"item_type": "news", "item_id": n.url_hash, "ticker": n.ticker, "company": name,
                "title": n.title, "body": n.summary, "source": n.source, "url": n.url,
                "published_at": n.published_at.astimezone(IST).isoformat()}
    q = (select(Filing, Watchlist.name).join(Watchlist, Watchlist.symbol == Filing.ticker)
         .where(Watchlist.is_demo.is_(demo),
                func.cast(Filing.id, Label.item_id.type).notin_(_labelled_ids(s, "filing")),
                func.cast(Filing.id, Label.item_id.type).notin_(skip or [""]))
         .order_by(func.md5(func.cast(Filing.id, Label.item_id.type))).limit(1))
    row = s.execute(q).first()
    if row is None:
        return None
    f, name = row
    return {"item_type": "filing", "item_id": str(f.id), "ticker": f.ticker, "company": name,
            "title": f.subject, "body": f.details, "source": "NSE announcement", "url": f.url,
            "published_at": f.published_at.astimezone(IST).isoformat()}


def _exists(s: Session, item_type: str, item_id: str) -> bool:
    if item_type == "news":
        return s.get(NewsItem, item_id) is not None
    return item_id.isdigit() and s.get(Filing, int(item_id)) is not None


def save(s: Session, data: LabelIn, labelled_by: str | None) -> dict[str, Any]:
    """Insert or update one label. New labels go to the dev set until it holds 30."""
    if not _exists(s, data.item_type, data.item_id):
        raise LookupError(f"no stored {data.item_type} with id {data.item_id}")
    row = s.get(Label, (data.item_type, data.item_id))
    if row is None:
        dev = s.scalar(select(func.count()).select_from(Label).where(Label.split == "dev")) or 0
        row = Label(item_type=data.item_type, item_id=data.item_id,
                    split="dev" if dev < DEV_SET_SIZE else "test")
        s.add(row)
    row.true_signal, row.impact = data.true_signal, data.impact
    row.event_type = data.event_type if data.item_type == "filing" else None
    row.note, row.labelled_by, row.labelled_at = data.note, labelled_by, utcnow()
    s.flush()
    return {"item_type": row.item_type, "item_id": row.item_id, "split": row.split}


def stats(s: Session) -> dict[str, Any]:
    """Labels per item type and split, and how many dev labels are still needed."""
    out: dict[str, dict[str, int]] = {"news": {"dev": 0, "test": 0}, "filing": {"dev": 0, "test": 0}}
    for t, split, n in s.execute(select(Label.item_type, Label.split, func.count())
                                 .group_by(Label.item_type, Label.split)):
        out.setdefault(t, {"dev": 0, "test": 0})[split] = n
    dev = sum(v["dev"] for v in out.values())
    return {"by_type": out, "total": sum(sum(v.values()) for v in out.values()),
            "dev_needed": max(DEV_SET_SIZE - dev, 0), "dev_size": DEV_SET_SIZE,
            "choices": {"signal": list(get_args(Signal)), "impact": list(get_args(Impact)),
                        "event_type": list(get_args(EventType))}}
