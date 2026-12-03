"""F14: aliases + must-match words; source tiers."""

from app.demo.fixtures import BY_SYMBOL, news_rows
from app.etl.relevance import is_relevant, source_tier
from app.watchlist import DEFAULT_WATCHLIST


def test_generic_alias_does_not_match_unrelated_news():
    must = ["Vayu Motors"]
    assert not is_relevant("Cyclone Vayu weakens over the Arabian Sea", must)
    assert is_relevant("Vayu Motors monthly sales steady", must)


def test_whole_words_only_and_case_insensitive():
    assert is_relevant("zomato parent posts loss", ["Zomato"])
    assert not is_relevant("Eternally grateful, says actor", ["Eternal"])
    assert is_relevant("Eternal Q3 results beat estimates", ["Eternal"])
    assert not is_relevant("Anything", [])


def test_live_watchlist_has_15_tickers_with_must_match():
    assert len(DEFAULT_WATCHLIST) == 15
    assert all(r["must_match"] for r in DEFAULT_WATCHLIST)
    eternal = next(r for r in DEFAULT_WATCHLIST if r["symbol"] == "ETERNAL")
    assert {"Eternal", "Zomato"} <= set(eternal["must_match"])
    assert "TATAMOTORS" not in {r["symbol"] for r in DEFAULT_WATCHLIST}


def test_demo_filter_drops_the_cyclone_story():
    from datetime import date

    kept = [n for n in news_rows(date(2026, 12, 3))
            if is_relevant(n["title"], BY_SYMBOL[n["ticker"]]["must_match"])]
    titles = " ".join(n["title"] for n in kept)
    assert "Cyclone" not in titles and "Vayu Motors" in titles


def test_source_tiers():
    assert source_tier("https://www.nseindia.com/x") == 1
    assert source_tier("https://economictimes.indiatimes.com/a") == 2
    assert source_tier("https://random-blog.example/a") == 3
