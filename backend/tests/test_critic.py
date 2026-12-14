"""F17 per-ticker isolation, F8 fingerprints, revision rule, rules critic behaviour."""

from app.agents.critic import fingerprint, latest_findings, review_all, revision_requests, rules_verdict
from app.agents.schemas import Bundle, Finding, NewsInput


def b(t="AAA", **kw) -> Bundle:
    return Bundle(ticker=t, name=t, session_date="2026-12-03", **kw)


def f(agent, signal="neutral", impact="none", conf=0.6, t="AAA", ev=None, attempt=1, method="rules"):
    return Finding(ticker=t, agent=agent, signal=signal, impact=impact, confidence=conf,
                   summary=f"{agent} says {signal}", evidence_ids=ev or [f"{agent}:1"],
                   attempt=attempt, method=method)


def test_one_failing_ticker_gets_error_verdict_and_others_continue():  # F17
    bundles = {"AAA": b("AAA"), "BAD": b("BAD"), "CCC": b("CCC")}
    findings = [f("quant", "negative", "high", t="AAA"), f("quant", t="BAD"), f("quant", t="CCC")]

    def review(bundle, fs):
        if bundle.ticker == "BAD":
            raise RuntimeError("boom")
        return rules_verdict(bundle, fs)

    verdicts, _ = review_all(bundles, findings, allow_revision=False, review_fn=review)
    assert verdicts["BAD"].severity == "error" and "boom" in verdicts["BAD"].rationale
    assert verdicts["AAA"].severity == "high" and verdicts["CCC"].severity == "none"


def test_bundle_load_error_and_failed_agents_are_visible():
    v = rules_verdict(b(error="yfinance timeout"), [])
    assert v.severity == "error" and v.headline.startswith("Not analysed")
    v = rules_verdict(b(), [f("news", method="error")])
    assert v.severity == "error"
    v = rules_verdict(b(stale=True), [])
    assert v.severity == "none" and "no price bar" in v.headline


def test_fingerprint_is_stable_and_order_independent():  # F8
    a = fingerprint("AAA", "regulatory", "down", ["news:2", "news:1", "news:1"])
    assert a == fingerprint("AAA", "regulatory", "down", ["news:1", "news:2"])
    assert a != fingerprint("AAA", "regulatory", "up", ["news:1", "news:2"])
    assert a != fingerprint("AAA", "regulatory", "down", ["news:1", "news:3"])


def test_latest_attempt_wins():
    fs = [f("news", "positive", attempt=1), f("news", "negative", attempt=2)]
    assert latest_findings(fs)[("AAA", "news")].signal == "negative"


def n(i, tier):
    return NewsInput(id=f"news:{i}", title=f"headline {i}", source="src", tier=tier,
                     published_at="2026-12-03T10:00")


def test_lone_news_claim_is_capped_at_medium():
    bundle = b(news=[n(1, 2)])
    v = rules_verdict(bundle, [f("news", "positive", "high", conf=0.9, ev=["news:1"]), f("quant")])
    assert v.severity == "medium"


def test_news_only_medium_needs_credible_source_and_confidence():
    bundle = b(news=[n(1, 2), n(2, 3)])
    tier2 = f("news", "positive", "medium", conf=0.8, ev=["news:1"])
    assert rules_verdict(bundle, [tier2, f("quant")]).severity == "medium"
    tier3 = f("news", "positive", "medium", conf=0.9, ev=["news:2"])
    assert rules_verdict(bundle, [tier3, f("quant")]).severity == "low"
    unsure = f("news", "positive", "medium", conf=0.6, ev=["news:1"])
    assert rules_verdict(bundle, [unsure, f("quant")]).severity == "low"
    uncited = f("news", "positive", "high", conf=0.9, ev=["news:99"])  # id not in the bundle
    assert rules_verdict(bundle, [uncited, f("quant")]).severity == "low"


def test_news_medium_stands_when_a_filing_or_price_shock_backs_it():
    bundle = b(news=[n(2, 3)])
    news = f("news", "positive", "medium", conf=0.9, ev=["news:2"])
    assert rules_verdict(bundle, [news, f("filings", "positive", "medium")]).severity == "medium"
    assert rules_verdict(bundle, [news, f("quant", "positive", "medium")]).severity == "medium"


def test_revision_requested_only_for_weak_unsupported_contradiction():
    weak_news = f("news", "positive", "medium", conf=0.4)
    filing = f("filings", "negative", "medium", conf=0.7)
    reqs = revision_requests(b(), [weak_news, filing])
    assert len(reqs) == 1 and reqs[0].agent == "news"
    # quant agrees with the weak reading -> it is supported, no redo
    assert revision_requests(b(), [weak_news, filing, f("quant", "positive", "medium")]) == []
    # both confident -> no redo
    assert revision_requests(b(), [f("news", "positive", conf=0.8), filing]) == []
    # revisions are disabled after the first round
    _, reqs = review_all({"AAA": b()}, [weak_news, filing], allow_revision=False)
    assert reqs == []
