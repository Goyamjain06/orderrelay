"""Rules: English -> draft -> dry run -> approve -> activate."""

import json
import unicodedata
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import Connection, text

from app.active_rules import active_rules
from app.convert import Clarification, convert
from app.db import engine
from app.decide import ActiveRule
from app.dry_run import dry_run, fingerprint
from app.explain import explain
from app.llm import LLMProvider, get_provider
from app.rules import RuleDefinition
from app.schemas import INT4_MAX, INT8_MAX, Text

router = APIRouter(prefix="/rules", tags=["rules"])

RuleId = Annotated[int, Path(ge=1, le=INT8_MAX)]
Version = Annotated[int, Path(ge=1, le=INT4_MAX)]
Provider = Annotated[LLMProvider, Depends(get_provider)]
English = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]+$"
    ),
]


class NewVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: English
    written_by: Text


class NewRule(NewVersion):
    name: Text


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved_by: Text


class Deactivation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    deactivated_by: Text
    reason: Text


@router.post("", status_code=201)
def create_rule(body: NewRule, provider: Provider, response: Response):
    """Convert English to a draft. A clarification saves nothing."""
    return _convert_and_save(body, provider, response, name=body.name)


@router.post("/{rule_id}/versions", status_code=201)
def edit_rule(rule_id: RuleId, body: NewVersion, provider: Provider, response: Response):
    """Editing never changes a version: it adds a new draft."""
    with engine.connect() as conn:
        _versions(conn, rule_id)  # 404 before spending time on the LLM
    return _convert_and_save(body, provider, response, rule_id=rule_id)


@router.get("")
def list_rules():
    with engine.connect() as conn:
        rows = conn.execute(text(f"{SELECT_VERSIONS} ORDER BY v.rule_id, v.version"))
        return [_show(conn, row) for row in rows.mappings()]


@router.get("/{rule_id}")
def get_rule(rule_id: RuleId):
    """Every version of one rule, oldest first."""
    with engine.connect() as conn:
        return [_show(conn, row) for row in _versions(conn, rule_id)]


@router.post("/{rule_id}/versions/{version}/dry-run")
def dry_run_rule(rule_id: RuleId, version: Version,
                 limit: Annotated[int, Query(ge=1, le=10_000)] = 1000,
                 history: bool = False):
    """Test on the newest stored replies, together with the other active rules.

    `history` uses only the synthetic history, which exists only in the demo.

    A new dry run means new numbers, so an earlier approval no longer counts.
    """
    with engine.begin() as conn:
        _lock_rules(conn)
        row = _version(conn, rule_id, version)
        _require(row["status"] in ("draft", "approved"),
                 f"Version is {row['status']}: only a draft can be tested")
        candidate = ActiveRule(
            rule_id, version, RuleDefinition.model_validate(row["definition"])
        )
        summary = dry_run(conn, candidate, active_rules(conn), limit, history)
        _require(summary["total"] > 0, "There are no stored replies to test on")
        conn.execute(
            text("""
                UPDATE rule_versions
                SET status = 'draft', approved_by = NULL, approved_at = NULL,
                    dry_run_summary = :summary, dry_run_at = now()
                WHERE rule_id = :rule_id AND version = :version
            """),
            {"rule_id": rule_id, "version": version, "summary": json.dumps(summary)},
        )
    return summary


@router.post("/{rule_id}/versions/{version}/approve")
def approve_rule(rule_id: RuleId, version: Version, body: Approval):
    with engine.begin() as conn:
        _lock_rules(conn)
        row = _version(conn, rule_id, version)
        _require(row["status"] == "draft",
                 f"Version is {row['status']}: only a draft can be approved")
        _require_other_approver(row, body.approved_by)
        _require_fresh_dry_run(conn, row)
        conn.execute(
            text("""
                UPDATE rule_versions
                SET status = 'approved', approved_by = :approved_by, approved_at = now()
                WHERE rule_id = :rule_id AND version = :version
            """),
            {"rule_id": rule_id, "version": version, "approved_by": body.approved_by},
        )
        return _show(conn, _version(conn, rule_id, version))


@router.post("/{rule_id}/versions/{version}/activate")
def activate_rule(rule_id: RuleId, version: Version):
    """Retire the old version and activate this one, in one transaction."""
    with engine.begin() as conn:
        _lock_rules(conn)
        row = _version(conn, rule_id, version)
        _require(row["status"] == "approved",
                 f"Version is {row['status']}: approve it before activating")
        _require_other_approver(row, row["approved_by"])
        _require_fresh_dry_run(conn, row)
        key = {"rule_id": rule_id, "version": version}
        conn.execute(
            text("""
                UPDATE rule_versions SET status = 'retired'
                WHERE rule_id = :rule_id AND status = 'active'
            """), key,
        )
        conn.execute(
            text("""
                UPDATE rule_versions SET status = 'active'
                WHERE rule_id = :rule_id AND version = :version
            """), key,
        )
        return _show(conn, _version(conn, rule_id, version))


@router.post("/{rule_id}/versions/{version}/deactivate")
def deactivate_rule(rule_id: RuleId, version: Version, body: Deactivation):
    """Switch an active rule off. Old decisions and the version itself stay.

    The set of active rules changes, so every earlier dry run becomes stale.
    """
    with engine.begin() as conn:
        _lock_rules(conn)
        row = _version(conn, rule_id, version)
        _require(row["status"] == "active",
                 f"Version is {row['status']}: only an active rule can be switched off")
        conn.execute(
            text("""
                UPDATE rule_versions
                SET status = 'retired', deactivated_by = :by, deactivated_at = now(),
                    deactivation_reason = :reason
                WHERE rule_id = :rule_id AND version = :version
            """),
            {"rule_id": rule_id, "version": version,
             "by": body.deactivated_by, "reason": body.reason},
        )
        return _show(conn, _version(conn, rule_id, version))


# --- helpers ----------------------------------------------------------------

SELECT_VERSIONS = "SELECT r.name, v.* FROM rule_versions v JOIN rules r ON r.id = v.rule_id"


def _convert_and_save(body: NewVersion, provider: LLMProvider, response: Response,
                      name: str | None = None, rule_id: int | None = None):
    # The slow LLM call happens before any transaction is opened.
    result = convert(body.text, provider)
    if isinstance(result, Clarification):
        response.status_code = 200
        return {"result": "clarification", "message": result.message}

    with engine.begin() as conn:
        _lock_rules(conn)
        if rule_id is None:
            rule_id = conn.execute(
                text("INSERT INTO rules (name) VALUES (:name) RETURNING id"),
                {"name": name},
            ).scalar_one()
        version = conn.execute(
            text("""
                INSERT INTO rule_versions (rule_id, version, source_text, definition,
                                           llm_provider, llm_model, written_by)
                SELECT :rule_id, coalesce(max(version), 0) + 1, :source_text,
                       :definition, :provider, :model, :written_by
                FROM rule_versions WHERE rule_id = :rule_id
                RETURNING version
            """),
            {"rule_id": rule_id, "source_text": body.text,
             "definition": result.model_dump_json(),
             "provider": provider.name, "model": provider.model,
             "written_by": body.written_by},
        ).scalar_one()
        return {"result": "draft", **_show(conn, _version(conn, rule_id, version))}


def _lock_rules(conn: Connection) -> None:
    """One rule change at a time, so nothing can go stale between a check and
    the write after it. Workers can still read rules and decide meanwhile."""
    conn.execute(text("LOCK TABLE rule_versions IN SHARE ROW EXCLUSIVE MODE"))


def _versions(conn: Connection, rule_id: int):
    rows = conn.execute(
        text(f"{SELECT_VERSIONS} WHERE v.rule_id = :rule_id ORDER BY v.version"),
        {"rule_id": rule_id},
    ).mappings().all()
    if not rows:
        raise HTTPException(404, f"Rule {rule_id} not found")
    return rows


def _version(conn: Connection, rule_id: int, version: int):
    for row in _versions(conn, rule_id):
        if row["version"] == version:
            return row
    raise HTTPException(404, f"Rule {rule_id} has no version {version}")


def _require(condition: bool, problem: str) -> None:
    if not condition:
        raise HTTPException(409, problem)


def _same_name(one: str, other: str) -> bool:
    """Capitals and extra spaces do not make "asha  rao" someone else."""
    first, second = (" ".join(unicodedata.normalize("NFKC", name).casefold().split())
                     for name in (one, other))
    return first == second


def _require_other_approver(row, approver: str) -> None:
    """Names are only typed, so this shows the process. It is not security."""
    _require(row["written_by"] is not None,
             "Nobody recorded who wrote this version: write it again as a new version")
    _require(not _same_name(row["written_by"], approver),
             f"{row['written_by']} wrote this version, so someone else must approve it")


def _require_fresh_dry_run(conn: Connection, row) -> None:
    _require(row["dry_run_at"] is not None, "Do a dry run first")
    _require(_dry_run_is_fresh(conn, row),
             "The active rules changed after the dry run: do a new dry run")


def _dry_run_is_fresh(conn: Connection, row) -> bool:
    return row["dry_run_summary"]["active_rules"] == fingerprint(active_rules(conn))


def _show(conn: Connection, row) -> dict[str, Any]:
    """A version for the manager, with a plain English reading of the JSON."""
    return {
        **{name: row[name] for name in (
            "rule_id", "name", "version", "status", "source_text", "definition",
            "llm_provider", "llm_model", "written_by", "created_at",
            "dry_run_at", "dry_run_summary",
            "approved_by", "approved_at",
            "deactivated_by", "deactivated_at", "deactivation_reason",
        )},
        "dry_run_is_stale":
            row["status"] in ("draft", "approved") and row["dry_run_at"] is not None
            and not _dry_run_is_fresh(conn, row),
        "plain_english": explain(RuleDefinition.model_validate(row["definition"])),
    }
