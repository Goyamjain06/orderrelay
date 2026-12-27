"""A stand-in for the LLM: gives prepared answers and remembers every call."""

import copy
import json


class FakeLLM:
    name = "fake"
    model = "fake-model"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def generate(self, system, messages, schema):
        self.calls.append({"system": system, "messages": copy.deepcopy(messages),
                           "schema": schema})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def rule_answer(definition):
    return json.dumps({"answer": {"result": "rule", **definition}})


def question(message="Which limit?"):
    return json.dumps({"answer": {"result": "clarification", "message": message}})
