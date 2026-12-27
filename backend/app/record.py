"""Record what the real model answers for the example rules.

    docker compose run --rm -T api python -m app.record > backend/app/recorded_answers.json

The hosted demo has no language model, so it replays this file and labels it.
"""

import json
from datetime import UTC, datetime

from app.convert import convert
from app.llm import get_provider, prompt_hash
from app.sample import EXAMPLES


class _Recorder:
    def __init__(self, provider):
        self.provider, self.answers = provider, []

    def generate(self, system, messages, schema) -> str:
        self.prompt = prompt_hash(system, schema)
        self.answers.append(self.provider.generate(system, messages, schema))
        return self.answers[-1]


def main() -> None:
    provider = get_provider()
    if provider.name == "recorded":
        raise SystemExit("Record a real model, not a recording")
    answers = {}
    for english in EXAMPLES:
        recorder = _Recorder(provider)
        convert(english, recorder)  # stops here if the model never gives a valid answer
        answers[english] = recorder.answers
    print(json.dumps({
        "model": provider.model, "provider": provider.name,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "prompt_sha256": recorder.prompt, "answers": answers,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
