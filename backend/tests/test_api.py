"""API: public health, Supabase JWT auth (HS256 legacy + asymmetric JWKS), roles, decision flow,
and the internal approval-expiry hook."""

from datetime import date, datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app import runner
from app.agents.graph import Deps
from app.api import auth
from app.api.main import app
from app.config import get_settings

pytestmark = pytest.mark.db

SECRET = "test-jwt-secret-at-least-32-bytes-long!!"
OWNER = "owner@test.example"
READER = "reader@test.example"
CRON = "cron-secret"


def token(email, *, secret=SECRET, aud="authenticated", minutes=10, alg="HS256", key=None):
    claims = {"email": email, "aud": aud, "sub": "u1",
              "exp": datetime.now(timezone.utc) + timedelta(minutes=minutes)}
    return jwt.encode(claims, key or secret, algorithm=alg, headers={"kid": "k1"})


def hdr(tok):
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture
def api(db, monkeypatch):
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    monkeypatch.setenv("SUPABASE_URL", "https://proj.supabase.co")
    monkeypatch.setenv("OWNER_EMAIL", OWNER)
    monkeypatch.setenv("INTERNAL_CRON_SECRET", CRON)
    get_settings.cache_clear()
    from app.db.models import AppUser
    from app.db.session import session_scope
    with session_scope() as s:
        s.add(AppUser(email=READER, role="reader"))
    yield TestClient(app)
    get_settings.cache_clear()


def test_health_is_public(db):
    r = TestClient(app).get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "demo" and body["notice"] == "Educational project. Not investment advice."


def test_every_other_route_needs_a_valid_token(api):
    assert api.get("/runs").status_code == 401
    assert api.get("/runs", headers={"Authorization": "Basic x"}).status_code == 401
    assert api.get("/runs", headers=hdr("not-a-jwt")).status_code == 401
    assert api.get("/runs", headers=hdr(token(READER, minutes=-1))).status_code == 401  # expired
    assert api.get("/runs", headers=hdr(token(READER, aud="anon"))).status_code == 401
    assert api.get("/runs", headers=hdr(token(READER, secret="x" * 40))).status_code == 401  # forged
    assert api.get("/runs", headers=hdr(token("stranger@x.com"))).status_code == 403  # no role
    assert api.get("/runs", headers=hdr(token(READER))).status_code == 200
    assert api.post("/runs/x/decision", json={"decisions": {}}).status_code == 401


def test_hs256_refused_without_legacy_secret(api, monkeypatch):
    monkeypatch.delenv("SUPABASE_JWT_SECRET")
    get_settings.cache_clear()
    assert api.get("/runs", headers=hdr(token(READER))).status_code == 401


def test_asymmetric_token_verified_against_jwks(api, monkeypatch):
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    seen = {}

    def fake_key(tok, url):
        seen["url"] = url
        return priv.public_key()

    monkeypatch.setattr(auth, "signing_key", fake_key)
    ok = token(READER, alg="RS256", key=priv)
    assert api.get("/runs", headers=hdr(ok)).status_code == 200
    assert seen["url"] == "https://proj.supabase.co"
    bad = token(READER, alg="RS256", key=other)
    assert api.get("/runs", headers=hdr(bad)).status_code == 401
    none_alg = jwt.encode({"email": READER, "aud": "authenticated"}, None, algorithm="none")
    assert api.get("/runs", headers=hdr(none_alg)).status_code == 401


def test_decision_is_owner_only_and_records_who(api):
    out = runner.start_run("post_close", mode="demo", today=date(2026, 12, 3), deps=Deps())
    reader, owner = hdr(token(READER)), hdr(token(OWNER.upper()))  # email match ignores case
    detail = api.get(f"/runs/{out.run_id}", headers=reader).json()
    assert detail["status"] == "paused" and len(detail["verdicts"]) == 4
    body = {"decisions": {"BHARATFIN": "approve"}}
    assert api.post(f"/runs/{out.run_id}/decision", json=body, headers=reader).status_code == 403
    r = api.post(f"/runs/{out.run_id}/decision", json=body, headers=owner)
    assert r.status_code == 200 and r.json()["status"] == "done"
    v = [v for v in api.get(f"/runs/{out.run_id}", headers=reader).json()["verdicts"]
         if v["ticker"] == "BHARATFIN"][0]
    assert v["approval"] == "approved" and v["decided_by"] == OWNER
    assert api.post(f"/runs/{out.run_id}/decision", json=body, headers=owner).status_code == 409
    assert api.get("/runs/nope", headers=reader).status_code == 404
    assert api.post("/runs/nope/decision", json={"decisions": {}}, headers=owner).status_code == 404


def test_internal_expiry_needs_the_secret_and_expires_only_overdue_runs(api):
    out = runner.start_run("post_close", mode="demo", today=date(2026, 12, 3), deps=Deps())
    assert api.post("/internal/expire-approvals").status_code == 401
    bad = api.post("/internal/expire-approvals", headers={"X-Internal-Secret": "nope"})
    assert bad.status_code == 401
    # The run started today (real clock); its window closes at 20:00 IST today.
    before = runner.expire_overdue(now=datetime.now(timezone.utc) - timedelta(days=1))
    assert before == []
    r = api.post("/internal/expire-approvals", headers={"X-Internal-Secret": CRON})
    assert r.status_code == 200
    later = runner.expire_overdue(now=datetime.now(timezone.utc) + timedelta(days=1))
    expired = [o.run_id for o in later] + r.json()["expired"]
    assert out.run_id in expired
    reader = hdr(token(READER))
    assert api.get(f"/runs/{out.run_id}", headers=reader).json()["status"] == "expired"


def test_internal_expiry_disabled_without_configured_secret(api, monkeypatch):
    monkeypatch.delenv("INTERNAL_CRON_SECRET")
    get_settings.cache_clear()
    r = api.post("/internal/expire-approvals", headers={"X-Internal-Secret": ""})
    assert r.status_code == 503
