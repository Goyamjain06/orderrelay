"""One small interface in front of the LLM providers.

LLM_PROVIDER=ollama (default), bedrock, or recorded: real answers saved earlier,
for a demo server that has no model. Only the API uses this file; the
worker never imports it.
"""

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Protocol

import httpx

MAX_OUTPUT_TOKENS = 2000


class LLMError(Exception):
    """The model could not be used at all."""


class LLMTimeout(LLMError):
    pass


class NotRecorded(LLMError):
    """Only recorded answers are available, and this text has none."""


def prompt_hash(system: str, schema: dict[str, Any]) -> str:
    """Changes when the prompt or schema does, so an old recording is noticed."""
    return hashlib.sha256((system + json.dumps(schema, sort_keys=True)).encode()).hexdigest()


class LLMProvider(Protocol):
    name: str
    model: str

    def generate(self, system: str, messages: list[dict[str, str]],
                 schema: dict[str, Any]) -> str:
        """Return the model's answer: text that should be JSON for `schema`."""


class OllamaProvider:
    name = "ollama"

    def __init__(self, url: str, model: str, timeout: float):
        self.url, self.model, self.timeout = url, model, timeout

    def generate(self, system, messages, schema) -> str:
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, *messages],
            "format": schema,
            "think": False,
            "stream": False,
            "options": {
                "temperature": 0, "num_ctx": 8192, "num_predict": MAX_OUTPUT_TOKENS,
            },
        }
        try:
            response = httpx.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
            response.raise_for_status()
            return response.json()["message"]["content"]
        except httpx.TimeoutException as error:
            raise LLMTimeout(f"{self.model} gave no answer in {self.timeout:g}s") from error
        except httpx.HTTPStatusError as error:
            raise LLMError(f"Ollama: {error.response.text[:300]}") from error
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
            raise LLMError(f"Ollama: {type(error).__name__}: {error}") from error


class BedrockProvider:
    """AWS Bedrock. The schema is given as a tool that the model must call."""

    name = "bedrock"

    def __init__(self, model: str, timeout: float, client=None):
        self.model, self.timeout = model, timeout
        self.client = client or self._connect(timeout)

    @staticmethod
    def _connect(timeout: float):
        import boto3  # slow to import, so only when Bedrock is chosen
        from botocore.config import Config

        return boto3.client("bedrock-runtime", config=Config(
            read_timeout=timeout, retries={"total_max_attempts": 1},
        ))

    def generate(self, system, messages, schema) -> str:
        from botocore.exceptions import BotoCoreError, ClientError
        from botocore.exceptions import ConnectTimeoutError, ReadTimeoutError

        tool = {"name": "save_answer", "inputSchema": {"json": schema}}
        try:
            response = self.client.converse(
                modelId=self.model,
                system=[{"text": system}],
                messages=[
                    {"role": m["role"], "content": [{"text": m["content"]}]}
                    for m in messages
                ],
                toolConfig={
                    "tools": [{"toolSpec": tool}],
                    "toolChoice": {"tool": {"name": tool["name"]}},
                },
                inferenceConfig={"temperature": 0, "maxTokens": MAX_OUTPUT_TOKENS},
            )
            blocks = response["output"]["message"]["content"]
        except (ConnectTimeoutError, ReadTimeoutError) as error:
            raise LLMTimeout(f"{self.model} gave no answer in {self.timeout:g}s") from error
        except (BotoCoreError, ClientError, KeyError) as error:
            raise LLMError(f"Bedrock: {type(error).__name__}: {error}") from error
        for block in blocks:
            if "toolUse" in block:
                return json.dumps(block["toolUse"]["input"])
        return "".join(block.get("text", "") for block in blocks)


class RecordedProvider:
    """Replays what a real model answered. It never makes up an answer."""

    name = "recorded"

    def __init__(self, path: Path = Path(__file__).with_name("recorded_answers.json")):
        recording = json.loads(path.read_text(encoding="utf-8"))
        self.model, self.recorded_at = recording["model"], recording["recorded_at"]
        self.prompt, self.answers = recording["prompt_sha256"], recording["answers"]

    def generate(self, system, messages, schema) -> str:
        english = json.loads(messages[0]["content"])["manager_text"]
        attempt = len(messages) // 2  # a retry adds two messages
        answers = self.answers.get(english, [])
        if attempt >= len(answers):
            raise NotRecorded(
                "This hosted demo has no language model. Live conversion runs only in the "
                "local version. Here you can use the example rules, which replay real "
                f"output recorded from {self.model}. Nothing was saved.")
        return answers[attempt]


def get_provider() -> LLMProvider:
    """Build the provider that the environment asks for."""
    provider = os.environ.get("LLM_PROVIDER", "ollama")
    # Long, because the first call also loads the model into memory.
    timeout = float(os.environ.get("LLM_TIMEOUT_SECONDS", "180"))
    if provider == "ollama":
        return OllamaProvider(
            os.environ.get("OLLAMA_URL", "http://localhost:11434"),
            os.environ.get("OLLAMA_MODEL", "qwen3:8b"), timeout,
        )
    if provider == "bedrock":
        model = os.environ.get("BEDROCK_MODEL_ID")
        if not model:
            raise LLMError("Set BEDROCK_MODEL_ID to use Bedrock")
        try:
            return BedrockProvider(model, timeout)
        except Exception as error:  # e.g. no AWS region configured
            raise LLMError(f"Bedrock: {type(error).__name__}: {error}") from error
    if provider == "recorded":
        return RecordedProvider()
    raise LLMError(f"Unknown LLM_PROVIDER {provider!r}: use ollama, bedrock or recorded")
