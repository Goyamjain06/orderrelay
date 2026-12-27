"""draft -> dry run -> approve -> activate, through the real API and Postgres."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError

import pytest
from sqlalchemy import text

import app.rules_api as rules_api
import app.worker as worker
from app.db import engine
from app.fake_data import generate, load
from app.llm import LLMError, LLMTimeout, get_provider
from app.main import app
from tests.fake_llm import FakeLLM, question, rule_answer
from tests.helpers import assert_each_reply_decided_once, count, query, wait_until
from tests.rule_examples import EXAMPLE, rule
from tests.test_exact_match_rule import EXACT_MATCH
from tests.test_llm import ollama_server

ENGLISH = ("Accept delays up to 3 days if the price is the same. "
           "Send anything above a 5% price increase for approval.")
LATE_REJECT = rule("reject", ("days_late", "gt", 3))
NEW_RULE = {"name": "Small delays", "text": ENGLISH}


@pytest.fixture
def llm():
    """Whatever is put in llm.answers is what "the model" says next."""
    fake = FakeLLM()
    app.dependency_overrides[get_provider] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def replies():
    orders, replies, _ = generate(300, seed=42)
    load(orders, replies)
    return replies


@pytest.fixture
def flow(client, llm):
    """Short calls for the steps of the flow."""

    class Flow:
        def create(self, definition=EXAMPLE, rule_id=None):
            llm.answers.append(rule_answer(definition))
            path = f"/rules/{rule_id}/versions" if rule_id else "/rules"
            body = {"text": ENGLISH} if rule_id else NEW_RULE
            response = client.post(path, json=body)
            assert response.status_code == 201, response.text
            return response.json()["rule_id"], response.json()["version"]

        def dry_run(self, key):
            return client.post(f"/rules/{key[0]}/versions/{key[1]}/dry-run")

        def approve(self, key):
            return client.post(f"/rules/{key[0]}/versions/{key[1]}/approve",
                               json={"approved_by": "Manager"})

        def activate(self, key):
            return client.post(f"/rules/{key[0]}/versions/{key[1]}/activate")

        def all_steps(self, key):
            steps = [self.dry_run(key), self.approve(key), self.activate(key)]
            assert [s.status_code for s in steps] == [200] * 3, [s.text for s in steps]
            return steps[0].json()

        def status(self, key):
            return query("SELECT status FROM rule_versions "
                         "WHERE rule_id = :r AND version = :v", r=key[0], v=key[1])[0]["status"]

    return Flow()


def decide_everything():
    while worker.process_next():
        pass


# --- Creating drafts --------------------------------------------------------

def test_draft_is_saved_with_its_origin_and_plain_english(client, llm):
    llm.answers.append(rule_answer(EXAMPLE))
    response = client.post("/rules", json=NEW_RULE)
    assert response.status_code == 201
    draft = response.json()
    assert (draft["result"], draft["version"], draft["status"]) == ("draft", 1, "draft")
    assert draft["plain_english"][1] == (
        "SEND TO A HUMAN if unit price is more than 5% higher.")
    [row] = query("SELECT * FROM rule_versions")
    assert (row["source_text"], row["definition"]) == (ENGLISH, EXAMPLE)
    assert (row["llm_provider"], row["llm_model"]) == ("fake", "fake-model")
    assert client.get(f"/rules/{draft['rule_id']}").json()[0]["definition"] == EXAMPLE
    assert len(client.get("/rules").json()) == 1


@pytest.mark.parametrize("answers, status, words", [
    ([question("How many days?")], 200, "How many days?"),
    (["nonsense", "nonsense"], 502, "No rule was saved"),
    ([LLMTimeout("m gave no answer")], 504, "too long"),
    ([LLMError("connection refused")], 503, "not available"),
])
def test_nothing_is_saved_unless_the_rule_is_valid(client, llm, answers, status, words):
    llm.answers += answers
    response = client.post("/rules", json=NEW_RULE)
    assert response.status_code == status
    assert words in response.text
    assert count("rules") == count("rule_versions") == 0


def test_editing_adds_a_new_draft_and_keeps_the_active_version(flow, replies):
    first = flow.create()
    flow.all_steps(first)
    second = flow.create(LATE_REJECT, rule_id=first[0])
    assert second == (first[0], 2)
    assert (flow.status(first), flow.status(second)) == ("active", "draft")
    assert flow.activate(second).status_code == 409


def test_unknown_rules_and_versions(client, flow, llm):
    assert client.get("/rules/99").status_code == 404
    assert client.post("/rules/99/versions", json={"text": "x"}).status_code == 404
    assert llm.calls == []  # no model time was wasted
    rule_id, _ = flow.create()
    assert flow.dry_run((rule_id, 9)).status_code == 404


# --- The order of the steps -------------------------------------------------

def test_no_step_can_be_skipped(flow, replies):
    key = flow.create()
    assert flow.activate(key).status_code == 409  # no dry run, no approval
    assert flow.approve(key).status_code == 409  # no dry run
    assert flow.dry_run(key).status_code == 200
    assert flow.activate(key).status_code == 409  # still not approved
    assert flow.status(key) == "draft"
    assert flow.approve(key).json()["approved_by"] == "Manager"
    assert flow.activate(key).json()["status"] == "active"
    for step in (flow.dry_run, flow.approve, flow.activate):
        assert step(key).status_code == 409  # already active


def test_activation_retires_the_old_version(flow, replies):
    first = flow.create()
    flow.all_steps(first)
    second = flow.create(LATE_REJECT, rule_id=first[0])
    flow.all_steps(second)
    assert (flow.status(first), flow.status(second)) == ("retired", "active")


def test_failed_activation_keeps_the_old_version_active(flow, replies):
    """Retiring and activating happen together or not at all."""
    first = flow.create()
    flow.all_steps(first)
    second = flow.create(LATE_REJECT, rule_id=first[0])
    flow.dry_run(second), flow.approve(second)
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE FUNCTION fail() RETURNS trigger LANGUAGE plpgsql AS
            $$ BEGIN RAISE EXCEPTION 'disk full'; END $$;
            CREATE TRIGGER fail BEFORE UPDATE ON rule_versions FOR EACH ROW
            WHEN (NEW.status = 'active') EXECUTE FUNCTION fail();
        """))
    try:
        with pytest.raises(Exception, match="disk full"):
            flow.activate(second)
    finally:
        with engine.begin() as conn:
            conn.execute(text("DROP TRIGGER fail ON rule_versions; DROP FUNCTION fail"))
    assert (flow.status(first), flow.status(second)) == ("active", "approved")


def test_dry_run_is_stale_after_the_active_rules_change(flow, replies):
    waiting, approved, other = flow.create(), flow.create(), flow.create(LATE_REJECT)
    flow.dry_run(waiting)
    flow.dry_run(approved), flow.approve(approved)

    flow.all_steps(other)  # changes the set of active rules

    for response in (flow.approve(waiting), flow.activate(approved)):
        assert response.status_code == 409
        assert "do a new dry run" in response.text
    # New numbers need a new approval.
    assert flow.dry_run(approved).status_code == 200
    assert flow.status(approved) == "draft"
    assert flow.activate(approved).status_code == 409
    assert flow.approve(approved).status_code == 200
    assert flow.activate(approved).status_code == 200


def test_two_activations_at_once_cannot_both_use_the_old_dry_run(
    flow, replies, monkeypatch
):
    keys = [flow.create(), flow.create(LATE_REJECT)]
    for key in keys:
        flow.dry_run(key), flow.approve(key)

    # Hold each request between its check and its write, so that without the
    # table lock both would pass the check before either one writes.
    both_checked = Barrier(2)
    real_check = rules_api._require_fresh_dry_run

    def check_then_wait(conn, row):
        real_check(conn, row)
        try:
            both_checked.wait(timeout=0.5)
        except BrokenBarrierError:
            pass  # expected: the lock keeps the other request out

    monkeypatch.setattr(rules_api, "_require_fresh_dry_run", check_then_wait)
    with ThreadPoolExecutor(2) as pool:
        codes = sorted(r.status_code for r in pool.map(flow.activate, keys))
    assert codes == [200, 409]
    assert count("rule_versions", "status = 'active'") == 1


# --- Dry run ----------------------------------------------------------------

def test_dry_run_writes_no_decisions(flow, replies):
    before = query("SELECT * FROM replies ORDER BY id")
    result = flow.dry_run(flow.create()).json()
    assert result["total"] == sum(result["counts"].values()) == 300
    assert count("decisions") == count("audit_log") == 0
    assert query("SELECT * FROM replies ORDER BY id") == before


def test_dry_run_needs_replies(flow):
    assert flow.dry_run(flow.create()).status_code == 409


def test_dry_run_samples_and_changes(flow, replies):
    result = flow.dry_run(flow.create()).json()
    for outcome, samples in result["samples"].items():
        assert len(samples) == min(3, result["counts"][outcome])
        assert all(s["outcome_now"] == "human_approval" for s in samples)
    # No rule is active, so everything goes to a human now.
    accepted = result["counts"]["auto_accept"]
    assert accepted > 0
    assert result["changed"] == accepted
    assert result["changes"] == [
        {"from": "human_approval", "to": "auto_accept", "count": accepted}]


def test_dry_run_replaces_its_own_old_version(flow, replies):
    first = flow.create()
    flow.all_steps(first)
    accepted = flow.dry_run(flow.create()).json()["counts"]["auto_accept"]
    second = flow.create(LATE_REJECT, rule_id=first[0])
    result = flow.dry_run(second).json()
    assert result["counts"]["auto_accept"] == 0  # version 1 no longer counts
    assert {"from": "auto_accept", "to": "human_approval", "count": accepted} in result["changes"]


@pytest.mark.parametrize("already_active", [[], [LATE_REJECT, EXACT_MATCH]],
                         ids=["alone", "with-other-rules"])
def test_dry_run_counts_equal_the_real_decisions(flow, replies, already_active):
    for definition in already_active:
        flow.all_steps(flow.create(definition))
    predicted = flow.all_steps(flow.create())["counts"]

    decide_everything()

    assert_each_reply_decided_once([r["message_id"] for r in replies])
    real = {r["outcome"]: r["n"] for r in query(
        "SELECT outcome, count(*) AS n FROM decisions GROUP BY outcome")}
    assert real == {outcome: n for outcome, n in predicted.items() if n}
    if already_active:
        assert all(predicted.values())  # all three groups were really tested


def test_activation_never_changes_old_decisions(flow, replies):
    decide_everything()
    before = query("SELECT * FROM decisions ORDER BY id")
    flow.all_steps(flow.create())
    decide_everything()
    assert query("SELECT * FROM decisions ORDER BY id") == before


def test_exact_match_draft_goes_through_the_same_flow(client, flow, replies):
    # The same row that migration 0003 inserts.
    with engine.begin() as conn:
        rule_id = conn.execute(text("""
            WITH r AS (INSERT INTO rules (name) VALUES ('Exact match') RETURNING id)
            INSERT INTO rule_versions (rule_id, version, source_text, definition)
            SELECT id, 1, 'Accept a reply that matches the order exactly.', :d FROM r
            RETURNING rule_id
        """), {"d": json.dumps(EXACT_MATCH)}).scalar_one()
    key = (rule_id, 1)
    assert flow.activate(key).status_code == 409
    predicted = flow.all_steps(key)
    decide_everything()
    assert count("decisions", "outcome = 'auto_accept'") == predicted["counts"]["auto_accept"] > 0
    assert count("audit_log", f"rule_id = {rule_id} AND rule_version = 1") == (
        predicted["counts"]["auto_accept"])


# --- The worker never uses the LLM ------------------------------------------

def test_worker_does_not_even_load_the_llm_code():
    code = ("import sys, app.worker; print([m for m in "
            "('app.llm', 'app.convert', 'httpx', 'boto3') if m in sys.modules])")
    output = subprocess.run([sys.executable, "-c", code], capture_output=True,
                            text=True, check=True, env=os.environ)
    assert output.stdout.strip() == "[]"


def test_worker_makes_zero_llm_calls(client, flow, replies, start_worker, monkeypatch):
    flow.all_steps(flow.create())
    with ollama_server(body={"message": {"content": question()}}) as (url, calls):
        monkeypatch.setenv("LLM_PROVIDER", "ollama")
        monkeypatch.setenv("OLLAMA_URL", url)
        start_worker()  # a real process that inherits this address
        wait_until(lambda: count("replies", "status = 'pending'") == 0)
        assert count("decisions") == 300
        assert calls == []

        # The counter does work: creating a rule through the API is seen.
        app.dependency_overrides.clear()
        assert client.post("/rules", json=NEW_RULE).json()["result"] == "clarification"
        assert len(calls) == 1
