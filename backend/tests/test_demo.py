import json
import os
import subprocess
import sys
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import sample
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
    result = start(DEMO_MODE="true")  # orderrelay_test, not ..._demo
    assert result.returncode != 0
    assert "must end in _demo" in result.stderr


def test_demo_mode_fills_an_empty_demo_database():
    url = engine.url.set(database=f"{engine.url.database}_demo")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}"'))
        conn.execute(text(f'CREATE DATABASE "{url.database}" TEMPLATE template0'))
        env = {"DATABASE_URL": url.render_as_string(hide_password=False)}
        try:
            subprocess.run(["alembic", "upgrade", "head"], check=True,
                           capture_output=True, env={**os.environ, **env})
            result = start(DEMO_MODE="true", **env)
            assert "/demo/reset" in result.stdout, result.stderr
        finally:
            conn.execute(text(f'DROP DATABASE "{url.database}" WITH (FORCE)'))


def test_reset_restores_only_the_sample(client, activate_rule):
    app = FastAPI()
    app.include_router(demo_only)
    activate_rule(RULE)
    client.post("/orders", json={"order_id": "X", "item": "a", "quantity": 1,
                                 "unit_price": "1", "delivery_date": "2027-01-01"})
    with TestClient(app) as demo:
        for _ in range(2):  # also when used again after a full run
            assert demo.post("/demo/reset").status_code == 200
            assert {t: count(t) for t in TABLES if count(t)} == {"orders": 3}
            xml = client.get("/sample").json()["xml"]
            client.post("/acknowledgments", content=xml, headers={"X-Message-ID": "ACK-1"})
            activate_rule(RULE)
            decide_everything()
            assert [d["outcome"] for d in query("SELECT outcome FROM decisions ORDER BY id")] == [
                "auto_accept", "human_approval", "reject"]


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
        (2, "0", 0), (0, "7", 0), (14, "0", -20)]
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
    assert [p.outcome for p in plan(read_ack(run("xml")), order)] == [None] * 3
