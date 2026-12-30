"""Whoever wrote a rule version cannot approve it. Names are only typed."""

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import engine
from app.fake_data import load
from tests.conftest import ALEMBIC
from tests.fake_llm import rule_answer
from tests.helpers import count, decide_everything, query
from tests.rule_examples import ENGLISH, EXAMPLE, NEW_RULE, rule
from tests.test_worker import ORDER
from tests.test_worker_rules import LATE_3


def forget_author():
    """Like a version from before authors were recorded."""
    with engine.begin() as conn:
        conn.execute(text("UPDATE rule_versions SET written_by = NULL"))


def test_each_version_keeps_its_own_author(client, llm):
    llm.answers += [rule_answer(EXAMPLE), rule_answer(EXAMPLE)]
    first = client.post("/rules", json={**NEW_RULE, "written_by": " Asha "}).json()
    path = f"/rules/{first['rule_id']}"
    client.post(f"{path}/versions", json={"text": ENGLISH, "written_by": "Ravi"})
    assert [v["written_by"] for v in client.get(path).json()] == ["Asha", "Ravi"]


@pytest.mark.parametrize("name", [None, " ", "x" * 201])
def test_an_author_is_required(client, llm, name):
    body = {**NEW_RULE, "written_by": name}
    if name is None:
        del body["written_by"]
    assert client.post("/rules", json=body).status_code == 422
    assert llm.calls == [] and count("rules") == 0


@pytest.mark.parametrize("name", ["Author", "author", "  AUTHOR ", "\uff21uthor"])
def test_the_author_cannot_approve(flow, replies, name):
    key = flow.create()
    flow.dry_run(key)
    response = flow.approve(key, name)
    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Author wrote this version, so someone else must approve it")
    assert flow.status(key) == "draft"
    assert flow.activate(key).status_code == 409
    assert flow.approve(key, "Someone else").status_code == 200


def test_spaces_inside_a_name_do_not_make_a_new_person(client, flow, llm, replies):
    llm.answers.append(rule_answer(EXAMPLE))
    created = client.post("/rules", json={**NEW_RULE, "written_by": "Asha Rao"}).json()
    key = created["rule_id"], 1
    flow.dry_run(key)
    assert flow.approve(key, "asha   rao").status_code == 409
    assert flow.approve(key, "Asha Roy").status_code == 200


def test_without_a_recorded_author_nothing_is_approved_or_activated(flow, replies):
    key = flow.create()
    flow.dry_run(key)
    forget_author()
    assert "write it again" in flow.approve(key).text
    with engine.begin() as conn:  # approved before the upgrade
        conn.execute(text("UPDATE rule_versions SET status = 'approved', "
                          "approved_by = 'Manager', approved_at = now()"))
    response = flow.activate(key)
    assert response.status_code == 409 and "write it again" in response.text


def test_the_database_refuses_it_too(flow):
    flow.create()
    with pytest.raises(IntegrityError, match="approver_is_not_author"):
        with engine.begin() as conn:
            conn.execute(text("UPDATE rule_versions SET approved_by = ' AUTHOR'"))


def test_audit_log_shows_both_names(client, flow, replies):
    flow.all_steps(flow.create())
    load([ORDER], [{**LATE_3, "message_id": "NEW"}])
    decide_everything()
    row = client.get("/audit-log").json()["decisions"][0]
    names = {"written_by": "Author", "approved_by": "Manager"}
    assert (row["message_id"], row["rule_people"]) == ("NEW", names)
    assert names.items() <= row["matched_rules"][0].items()
    # Stored as before: the names are read from the rule version.
    assert "written_by" not in query(
        "SELECT matched_rules FROM audit_log ORDER BY id DESC LIMIT 1")[0]["matched_rules"][0]


def test_audit_log_names_everyone_when_rules_disagree(client, activate_rule):
    activate_rule(EXAMPLE)
    activate_rule(rule("reject", ("days_late", "gte", 3)))
    load([ORDER], [LATE_3])
    decide_everything()
    [row] = client.get("/audit-log").json()["decisions"]
    assert (row["reason"], row["rule_people"]) == ("rules_disagree", None)
    assert [(m["written_by"], m["approved_by"]) for m in row["matched_rules"]] == [
        ("Test Author", "Test Manager")] * 2


def test_audit_log_without_a_rule_or_an_author(client, activate_rule):
    load([ORDER], [LATE_3])
    decide_everything()
    activate_rule(EXAMPLE)
    forget_author()
    load([ORDER], [{**LATE_3, "message_id": "NEW"}])
    decide_everything()
    new, old = client.get("/audit-log").json()["decisions"]
    assert old["rule_people"] is None
    assert new["rule_people"] == {"written_by": None, "approved_by": "Test Manager"}


def test_the_upgrade_keeps_an_active_rule_and_invents_no_author(activate_rule):
    activate_rule(EXAMPLE)
    command.downgrade(ALEMBIC, "0006")
    command.upgrade(ALEMBIC, "head")
    [row] = query("SELECT status, written_by, approved_by FROM rule_versions")
    assert dict(row) == {"status": "active", "written_by": None,
                         "approved_by": "Test Manager"}
