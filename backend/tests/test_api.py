"""API smoke tests: health, run detail, decision endpoint (409 when not paused)."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import runner
from app.agents.graph import Deps
from app.api.main import app

pytestmark = pytest.mark.db


def test_health_is_public(db):
    r = TestClient(app).get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "demo" and body["notice"] == "Educational project. Not investment advice."


def test_decision_flow(db):
    client = TestClient(app)
    out = runner.start_run("post_close", mode="demo", today=date(2026, 12, 3), deps=Deps())
    detail = client.get(f"/runs/{out.run_id}").json()
    assert detail["status"] == "paused" and len(detail["verdicts"]) == 4
    r = client.post(f"/runs/{out.run_id}/decision",
                    json={"decisions": {"BHARATFIN": "approve"}, "decided_by": "owner@test"})
    assert r.status_code == 200 and r.json()["status"] == "done"
    again = client.post(f"/runs/{out.run_id}/decision", json={"decisions": {"BHARATFIN": "approve"}})
    assert again.status_code == 409
    assert client.get("/runs/nope").status_code == 404
    assert client.post("/runs/nope/decision", json={"decisions": {}}).status_code == 404
