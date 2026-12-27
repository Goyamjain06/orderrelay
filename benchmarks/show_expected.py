"""Print the 30 English rules next to a plain reading of their expected JSON.

    docker compose run --rm -v ./benchmarks:/benchmarks -e PYTHONPATH=/srv \
        api python /benchmarks/show_expected.py

Uses no LLM. It also fails if an expected rule does not fit the rule schema.
"""

import json
from pathlib import Path

from app.explain import explain
from app.rules import RuleDefinition

for case in json.loads(Path(__file__).with_name("english_rules.json").read_text()):
    print(f"\n{case['id']:>2}. {case['text']}")
    if case["expected"] == "clarification":
        print(f"    -> ASK THE MANAGER: {case['why']}")
        continue
    for line in explain(RuleDefinition.model_validate(case["definition"])):
        print(f"    -> {line}")
