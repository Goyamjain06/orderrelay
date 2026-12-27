"""Benchmark 4: how many of the 30 English rules does a model convert correctly?

    docker compose run --rm -T -v ./benchmarks:/benchmarks -e PYTHONPATH=/srv \
        -e OLLAMA_MODEL=qwen3:8b api python /benchmarks/evaluate_rules.py > out.json

    ... python /benchmarks/evaluate_rules.py --self-test     # uses no model

A conversion is correct if it makes the same decision as the expected JSON on
every test reply around every limit. "Same decision" means the same outcome,
and that a rule asked for it in both cases: otherwise a wrong human_approval
rule would look correct, because "no rule matched" also goes to a human.
The JSON text may differ. Each rule is converted once, with the API's own code.
"""

import json
import statistics
import sys
import time
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
from pathlib import Path

from app.compare import compare
from app.convert import Clarification, convert
from app.decide import ActiveRule, decide
from app.llm import get_provider
from app.rules import RuleDefinition
from watchdog import step, watch

CASES = json.loads(Path(__file__).with_name("english_rules.json").read_text())
ORDER = {"item": "laptop", "quantity": 1000, "unit_price": Decimal("50000.00"),
         "delivery_date": date(2026, 6, 1)}
PAISA = Decimal("0.01")


def test_replies(*definitions: RuleDefinition):
    """Replies exactly at, just below and just above every limit, both ways."""
    days, units, prices = {0, 1}, {0, 1}, {Decimal(0), PAISA}
    for definition in definitions:
        for condition in (c for clause in definition.clauses for c in clause.conditions):
            value = condition.value
            if condition.field.startswith("days"):
                days |= {value - 1, value, value + 1}
            elif condition.field == "units_short_percent":
                near = int(value * ORDER["quantity"] / 100)
                units |= {near - 1, near, near + 1}
            elif condition.field.startswith("units"):
                units |= {value - 1, value, value + 1}
            elif condition.field.startswith("price"):
                if condition.field.endswith("percent"):
                    value = value * ORDER["unit_price"] / 100
                prices |= {value - PAISA, value, value + PAISA}

    def both_ways(numbers):
        return sorted({sign * n for n in numbers for sign in (1, -1)})

    for late, extra, price, item in product(
            both_ways(days), both_ways(units), both_ways(prices), ("laptop", "monitor")):
        # Skip replies that cannot exist.
        if abs(late) > 100_000 or ORDER["quantity"] + extra < 0:
            continue
        if ORDER["unit_price"] + price < 0:
            continue
        yield compare(ORDER, {
            "item": item, "quantity": ORDER["quantity"] + extra,
            "unit_price": ORDER["unit_price"] + price,
            "delivery_date": ORDER["delivery_date"] + timedelta(days=late),
        })


def first_difference(expected: RuleDefinition, actual: RuleDefinition):
    """None if both always decide the same, else one reply where they do not."""
    for reply in test_replies(expected, actual):
        want, got = (_decision(reply, d) for d in (expected, actual))
        if want != got:
            return {"reply": reply.as_json(), "expected": want, "got": got}
    return None


def _decision(reply, definition: RuleDefinition) -> str:
    decision = decide(reply, [ActiveRule(1, 1, definition)])
    by = "by a rule" if decision.reason == "rule_matched" else "no rule decided"
    return f"{decision.outcome} ({by})"


def evaluate(provider) -> dict:
    results = []
    for case in CASES:
        step(f"rule {case['id']} of {len(CASES)}")
        start = time.perf_counter()
        try:
            answer = convert(case["text"], provider)
        except Exception as error:  # an unusable answer is a wrong answer
            answer = error
        seconds = time.perf_counter() - start

        row = {"id": case["id"], "text": case["text"], "expected": case["expected"],
               "seconds": round(seconds, 2), "correct": False}
        if isinstance(answer, Clarification):
            row |= {"got": "clarification", "message": answer.message,
                    "correct": case["expected"] == "clarification"}
        elif isinstance(answer, Exception):
            row |= {"got": "error", "message": f"{type(answer).__name__}: {answer}"}
        else:
            row |= {"got": "rule", "definition": answer.model_dump(mode="json")}
            if case["expected"] == "rule":
                expected = RuleDefinition.model_validate(case["definition"])
                row["wrong_decision"] = first_difference(expected, answer)
                row["correct"] = row["wrong_decision"] is None
        results.append(row)
        print(f"{row['id']:>2} {'ok   ' if row['correct'] else 'WRONG'} "
              f"{seconds:5.1f}s {row['text']}", file=sys.stderr, flush=True)
    return {
        "provider": provider.name, "model": provider.model,
        "correct": sum(r["correct"] for r in results), "total": len(results),
        "median_seconds": round(statistics.median(r["seconds"] for r in results), 2),
        "failed_ids": [r["id"] for r in results if not r["correct"]],
        "results": results,
    }


class PreparedAnswers:
    """For --self-test: gives the expected answers, or slightly wrong ones."""

    name = model = "self-test"

    def __init__(self, change):
        self.change = change

    def generate(self, system, messages, schema) -> str:
        text = json.loads(messages[0]["content"])["manager_text"]
        case = next(c for c in CASES if c["text"] == text)
        if case["expected"] == "clarification":
            return json.dumps({"answer": {"result": "clarification", "message": "?"}})
        clauses = json.loads(json.dumps(case["definition"]["clauses"]))
        self.change(clauses)
        return json.dumps({"answer": {"result": "rule", "clauses": clauses}})


def self_test() -> None:
    def reorder(clauses):
        """Other wording, same meaning: must still be correct."""
        clauses.reverse()
        for i, clause in enumerate(clauses):
            clause["id"] = f"renamed_{i}"
            clause["conditions"].reverse()

    def swap_boundary(clauses):
        """The smallest mistake: "up to" becomes "less than", and so on."""
        condition = clauses[0]["conditions"][0]
        if condition["field"] == "item_matches":
            condition["value"] = not condition["value"]
        else:
            swap = {"lte": "lt", "lt": "lte", "gt": "gte", "gte": "gt", "eq": "gt"}
            condition["operator"] = swap[condition["operator"]]

    same = evaluate(PreparedAnswers(reorder))
    broken = evaluate(PreparedAnswers(swap_boundary))
    clarifications = [c["id"] for c in CASES if c["expected"] == "clarification"]
    passed = [r["id"] for r in broken["results"] if r["correct"]]
    assert same["correct"] == 30, same["failed_ids"]
    assert passed == clarifications, f"mistakes not noticed in {passed}"
    print("self-test ok: 30/30 for the same meaning; every changed limit was noticed")


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        self_test()
    else:
        watch(limit=1200)  # 20 minutes for all 30 rules
        print(json.dumps(evaluate(get_provider()), indent=2, ensure_ascii=False))
