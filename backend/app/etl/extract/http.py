"""HTTP fetching with a timeout, retries with exponential backoff and a browser user agent
(NSE refuses requests without one)."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import httpx

log = logging.getLogger(__name__)

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")
TIMEOUT_S = 30.0


class FetchError(Exception):
    """A source could not be fetched after all retries."""


def get_bytes(
    url: str,
    *,
    retries: int = 3,
    backoff_s: float = 2.0,
    params: dict[str, str] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    not_found_ok: bool = False,
) -> bytes | None:
    """GET `url`; retry on network errors and 429/5xx. Returns None on 404 if `not_found_ok`."""
    last = ""
    for i in range(retries):
        try:
            r = httpx.get(url, params=params, timeout=TIMEOUT_S, follow_redirects=True,
                          headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
            if r.status_code == 404 and not_found_ok:
                return None
            if r.status_code == 200:
                return r.content
            last = f"HTTP {r.status_code}"
            if r.status_code < 500 and r.status_code != 429:
                break  # a 4xx other than 429 will not get better
        except httpx.HTTPError as exc:
            last = f"{type(exc).__name__}: {exc}"
        log.warning("fetch %s failed (%s), attempt %d/%d", url, last, i + 1, retries)
        if i < retries - 1:
            sleep(backoff_s * (2**i))
    raise FetchError(f"{url}: {last}")
