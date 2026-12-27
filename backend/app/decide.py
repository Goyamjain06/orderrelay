"""Decide what to do with a compared reply. Day 3 replaces this with rules."""

from dataclasses import dataclass, field
from typing import Any

from app.compare import Differences


@dataclass(frozen=True)
class Decision:
    outcome: str  # auto_accept, reject or human_approval
    reason: str
    rule_id: int | None = None
    rule_version: int | None = None
    matched_rules: list[dict[str, Any]] = field(default_factory=list)


def decide(differences: Differences | None) -> Decision:
    """`differences` is None when the order is unknown."""
    return Decision(outcome="human_approval", reason="no_matching_rule")
