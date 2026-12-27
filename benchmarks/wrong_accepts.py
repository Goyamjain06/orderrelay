"""Would a wrongly converted rule auto-accept a reply that it should not?

Reads the saved results of benchmark 4 and uses its own test replies. No model.

    docker compose run --rm -T --no-deps -v ./benchmarks:/benchmarks:ro -e PYTHONPATH=/srv \
        api python /benchmarks/wrong_accepts.py
"""

import json
from pathlib import Path

from app.decide import ActiveRule, decide
from app.rules import RuleDefinition
from evaluate_rules import CASES, test_replies

UNCHANGED = {"item_matches": True, "quantity_change": 0, "delay_days": 0}


def is_unchanged(reply) -> bool:
    values = reply.as_json()
    return (all(values[name] == value for name, value in UNCHANGED.items())
            and float(values["unit_price_change"]) == 0)


def outcome(reply, rule) -> str:
    return decide(reply, [ActiveRule(1, 1, rule)]).outcome


for model in ("qwen3-8b", "qwen3-4b"):
    path = Path(__file__).parent / "results" / f"4_rules_{model}.json"
    print(f"\n{model}")
    for result in json.loads(path.read_text())["results"]:
        if result["correct"]:
            continue
        case = next(c for c in CASES if c["id"] == result["id"])
        if result["got"] != "rule":
            print(f"  rule {case['id']:>2}: no rule was made, so nothing can be accepted")
            continue
        got = RuleDefinition.model_validate(result["definition"])
        if case["expected"] == "rule":
            expected = RuleDefinition.model_validate(case["definition"])
            replies = list(test_replies(expected, got))
            wrong = [r for r in replies if outcome(r, got) == "auto_accept"
                     and outcome(r, expected) != "auto_accept"]
        else:  # a question was expected, so every acceptance is wrong
            replies = list(test_replies(got))
            wrong = [r for r in replies if outcome(r, got) == "auto_accept"]
        unchanged = sum(is_unchanged(r) for r in wrong)
        print(f"  rule {case['id']:>2}: {len(replies)} test replies, wrongly accepted: "
              f"{len(wrong) - unchanged} changed, {unchanged} unchanged")
