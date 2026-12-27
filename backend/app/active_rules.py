"""Load the active rules. Used by the worker and by the dry run."""

from sqlalchemy import Connection, text

from app.decide import ActiveRule
from app.rules import RuleDefinition


def active_rules(conn: Connection) -> list[ActiveRule]:
    """Call this inside the decision's transaction, so the audit row always names
    the exact versions used. A broken rule raises: it is never skipped."""
    rows = conn.execute(
        text("""
            SELECT rule_id, version, definition FROM rule_versions
            WHERE status = 'active' ORDER BY rule_id
        """)
    ).mappings()
    return [
        ActiveRule(row["rule_id"], row["version"],
                   RuleDefinition.model_validate(row["definition"]))
        for row in rows
    ]
