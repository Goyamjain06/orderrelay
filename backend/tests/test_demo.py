import json
import os
import subprocess
import sys
import threading
from datetime import date, timedelta

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import demo_guard, sample
from app.ack_plan import plan
from app.ack_xml import read_ack
from app.db import engine
from app.demo import TABLES, demo_only
from tests.ack_examples import RULE
from tests.helpers import count, decide_everything, query


def start(**env):
    """Import the app in a new process, as uvicorn does, and list its paths."""
    code = "from app.main import app; print([r for r in app.openapi()['paths']])"
    return subprocess.run([sys.executable, "-c", code], text=True, capture_output=True,
                          env={**os.environ, **env})


def test_reset_does_not_exist_outside_demo_mode(client):
    assert client.post("/demo/reset").status_code == 404
    assert client.get("/sample").json()["demo_mode"] is False
    for value in ("", "false"):
        assert "/demo/reset" not in start(DEMO_MODE=value).stdout


def test_demo_mode_refuses_a_real_database():
    for name in (engine.url.database, "orderrelay_demo_x7k2"):
        url = engine.url.set(database=name).render_as_string(hide_password=False)
        result = start(DEMO_MODE="true", DATABASE_URL=url)
        assert result.returncode != 0
        assert "must end in _demo" in result.stderr


def test_demo_starts_clean_every_time():
    url = engine.url.set(database=f"{engine.url.database}_demo")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}"'))
        conn.execute(text(f'CREATE DATABASE "{url.database}" TEMPLATE template0'))
        env = {"DATABASE_URL": url.render_as_string(hide_password=False)}
        try:
            subprocess.run(["alembic", "upgrade", "head"], check=True,
                           capture_output=True, env={**os.environ, **env})
            demo = create_engine(url)
            for _ in range(2):
                result = start(DEMO_MODE="true", **env)
                assert "/demo/reset" in result.stdout, result.stderr
                with demo.begin() as db:
                    assert db.execute(text("SELECT count(*) FROM orders")).scalar_one() == 1003
                    db.execute(text("INSERT INTO rules (name) VALUES ('left over')"))
                    db.execute(text("DELETE FROM orders WHERE line_number = 3"))
            demo.dispose()
        finally:
            conn.execute(text(f'DROP DATABASE "{url.database}" WITH (FORCE)'))


@pytest.fixture
def shared():
    """A small app with only the demo routes and the limits."""
    demo_guard.forget()
    app = FastAPI()
    app.include_router(demo_only)
    app.add_middleware(demo_guard.DemoGuard)

    @app.post("/echo")
    async def echo(request: Request):
        return len(await request.body())

    @app.get("/read")
    def read():
        return "ok"

    with TestClient(app) as test_client:
        yield test_client
    demo_guard.forget()


def by(visitor, **more):
    return {"X-Visitor": visitor, **more}


def test_warns_before_wiping_someone_elses_run(shared, monkeypatch):
    assert shared.post("/demo/reset", headers=by("a")).status_code == 200
    assert shared.post("/demo/reset", headers=by("a")).status_code == 200  # their own
    refused = shared.post("/demo/reset", headers=by("b"))
    assert refused.status_code == 409 and refused.json()["in_use"] is True
    assert "less than a minute ago" in refused.json()["detail"]

    now = demo_guard.time.monotonic()
    monkeypatch.setattr(demo_guard.time, "monotonic", lambda: now + 130)
    assert "2 minutes ago" in shared.post("/demo/reset", headers=by("b")).json()["detail"]
    monkeypatch.setattr(demo_guard.time, "monotonic", lambda: now + 301)
    assert shared.post("/demo/reset", headers=by("b")).status_code == 200
    assert shared.post("/demo/reset", headers=by("c"), json={"force": True}).status_code == 200


def test_size_limit(shared):
    assert shared.post("/echo", content=b"x" * 16384).json() == 16384
    assert shared.post("/echo", content=b"x" * 16385).status_code == 413
    chunks = (b"x" * 7000 for _ in range(3))  # no Content-Length
    assert shared.post("/echo", content=chunks).status_code == 413


def test_rate_limits(shared, monkeypatch):
    now = demo_guard.time.monotonic()
    monkeypatch.setattr(demo_guard.time, "monotonic", lambda: now)
    one = {"X-Forwarded-For": "1.1.1.1"}
    assert [shared.post("/echo", headers=one).status_code for _ in range(41)] == [200] * 40 + [429]
    assert shared.get("/read", headers=one).status_code == 200  # reads are counted apart
    assert shared.post("/echo", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200
    # Pretending to be many addresses does not help.
    codes = [shared.post("/echo", headers={"X-Forwarded-For": f"3.0.0.{i}"}).status_code
             for i in range(200)]
    assert codes[-1] == 429
    monkeypatch.setattr(demo_guard.time, "monotonic", lambda: now + 60)
    assert shared.post("/echo", headers=one).status_code == 200


def test_a_full_demo_can_still_be_reset(shared, monkeypatch):
    monkeypatch.setattr(demo_guard, "WRITES_PER_RUN", 2)
    codes = [shared.post("/echo", headers=by("a")).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    assert shared.post("/demo/reset", headers=by("a")).status_code == 200
    assert shared.post("/echo", headers=by("a")).status_code == 200


def test_reset_while_the_worker_is_busy(shared, client):
    """No deadlock, no error, and nothing of the old run is left."""
    stop = threading.Event()

    def work():
        while not stop.is_set():
            decide_everything()

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    try:
        for number in range(15):
            xml = sample.acknowledgment(date.today())
            client.post("/acknowledgments", content=xml, headers={"X-Message-ID": f"A{number}"})
            assert shared.post("/demo/reset", headers=by("a")).status_code == 200
            assert count("ack_messages") == 0
    finally:
        stop.set()
        worker.join(10)
    assert (count("orders"), count("replies"), count("decisions")) == (1003, 1000, 1000)


def test_reset_restores_only_the_sample(client, activate_rule):
    app = FastAPI()
    app.include_router(demo_only)
    activate_rule(RULE)
    client.post("/orders", json={"order_id": "X", "item": "a", "quantity": 1,
                                 "unit_price": "1", "delivery_date": "2027-01-01"})
    with TestClient(app) as demo:
        for _ in range(2):  # also when used again after a full run
            assert demo.post("/demo/reset", headers=by("a")).status_code == 200
            assert {t: count(t) for t in TABLES if count(t)} == {
                "orders": 1003, **dict.fromkeys(
                    ("replies", "decisions", "audit_log", "human_reviews"), 1000)}
            xml = client.get("/sample").json()["revised"]["xml"]
            client.post("/acknowledgments", content=xml, headers={"X-Message-ID": "ACK-1"})
            activate_rule(RULE)
            decide_everything()
            assert [d["outcome"] for d in query("SELECT outcome FROM decisions WHERE id > 0 ORDER BY id")] == [
                "auto_accept", "human_approval", "reject"]


def test_only_the_browser_that_reset_learns_that_the_run_is_its_own(client):
    app = FastAPI()
    app.include_router(demo_only)
    with TestClient(app) as demo:
        first = demo.post("/demo/reset", headers=by("a")).json()["run"]
        assert client.get("/sample").json()["run"] == first
        second = demo.post("/demo/reset", headers=by("b"), json={"force": True}).json()["run"]
    assert client.get("/sample").json()["run"] == second != first


def test_reset_knows_every_table():
    found = query("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    assert {t["tablename"] for t in found} - {"alembic_version"} == set(TABLES)


@pytest.mark.parametrize("today", [date(2026, 12, 27), date(2028, 2, 29), date.today()])
def test_sample_dates_follow_today(today):
    xml = sample.acknowledgment(today)
    order_date = xml.split("OrderDate>")[1][:10]
    assert date.fromisoformat(order_date) == today - timedelta(days=2)
    due = {line["delivery_date"] for line in sample.purchase_order(today)["lines"]}
    assert due == {(today + timedelta(days=30)).isoformat()}


def test_home_page_example(client):
    data = client.get("/sample").json()
    assert [(x["differences"]["delay_days"], x["differences"]["price_change_percent"],
             x["differences"]["quantity_change"]) for x in data["lines"]] == [
        (5, "0", 0), (0, "7", 0), (14, "0", -20)]
    revised = [x["differences"] for x in data["revised"]["lines"]]
    assert revised[0]["delay_days"] == 2
    assert revised[1:] == [x["differences"] for x in data["lines"][1:]]
    assert (data["ordered"][1]["unit_price"], data["lines"][1]["unit_price"]) == (
        "8000.00", "8560.00")


def test_command_prints_a_message_the_api_accepts():
    def run(what):
        return subprocess.run([sys.executable, "-m", "app.sample", what],
                              capture_output=True, check=True).stdout
    order = {line["line_number"]: line for line in json.loads(run("order"))["lines"]}
    for line in order.values():
        line["delivery_date"] = date.fromisoformat(line["delivery_date"])
        line["unit_price"] = __import__("decimal").Decimal(line["unit_price"])
    for what in ("xml", "revised"):
        assert [p.outcome for p in plan(read_ack(run(what)), order)] == [None] * 3
