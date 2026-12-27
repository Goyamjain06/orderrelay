"""Shared by the worker tests."""

import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import text

from app.db import engine


def query(sql, **params):
    """Run one read in its own transaction, so it sees the latest commits."""
    with engine.connect() as conn:
        return conn.execute(text(sql), params).mappings().all()


def count(table, where="true"):
    return query(f"SELECT count(*) AS n FROM {table} WHERE {where}")[0]["n"]


def wait_until(condition, timeout=30):
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting for the condition")
        time.sleep(0.02)


class WorkerProcess:
    """A real `python -m app.worker` process, so it can really be killed."""

    def __init__(self, log_path: Path):
        self.log_path = log_path
        with log_path.open("w") as log_file:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "app.worker"],
                stdout=log_file, stderr=subprocess.STDOUT,
            )
        wait_until(lambda: "worker started" in self.log())

    def log(self):
        return self.log_path.read_text()

    def decided(self):
        """Message IDs this worker says it decided."""
        return [
            line.split("decided ")[1].split(":")[0]
            for line in self.log().splitlines() if "decided " in line
        ]

    def kill_9(self):
        self.process.kill()  # SIGKILL: no cleanup code can run
        return self.process.wait(timeout=10)

    def stop(self):
        self.process.terminate()
        return self.process.wait(timeout=10)


def assert_each_reply_decided_once(message_ids):
    rows = query("""
        SELECT r.message_id, r.status, count(DISTINCT d.id) AS decisions,
               count(a.id) AS audit_rows
        FROM replies r
        LEFT JOIN decisions d ON d.reply_id = r.id
        LEFT JOIN audit_log a ON a.decision_id = d.id
        GROUP BY r.id
    """)
    assert {r["message_id"] for r in rows} == set(message_ids)
    wrong = [
        dict(r) for r in rows
        if (r["status"], r["decisions"], r["audit_rows"]) != ("done", 1, 1)
    ]
    assert wrong == []


def decide_everything():
    from app.worker import process_next

    while process_next():
        pass
