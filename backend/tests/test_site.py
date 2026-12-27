"""The one web server of the hosted demo."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import site as site_module
from app.db import engine
from app.fake_data import load
from app.site import site
from tests.test_worker import ORDER, REPLY


@pytest.fixture
def hosted():
    return TestClient(site)


def test_api_is_under_api(hosted):
    assert hosted.get("/api/health").json() == {"status": "ok"}
    assert hosted.get("/api/rules/99").status_code == 404
    assert hosted.post("/api/orders", json={}).status_code == 422


def test_health_fails_when_nobody_decides(hosted):
    load([ORDER], [REPLY])
    assert hosted.get("/healthz").status_code == 200  # it only just arrived
    with engine.begin() as conn:
        conn.execute(text("UPDATE replies SET next_attempt_at = now() - interval '3 minutes'"))
    assert hosted.get("/healthz").status_code == 503


def test_health_fails_without_postgres(hosted, monkeypatch):
    nobody = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/none")
    monkeypatch.setattr(site_module, "engine", nobody)
    response = hosted.get("/healthz")
    assert (response.status_code, response.json()["detail"]) == (503, "Postgres does not answer")
