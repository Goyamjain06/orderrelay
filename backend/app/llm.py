"""One small interface in front of two LLM providers.

LLM_PROVIDER=ollama (default) or bedrock. Only the API uses this file; the
worker never imports it.
"""

import json
import os
from typing import Any, Protocol

import httpx

MAX_OUTPUT_TOKENS = 2000


class LLMError(Exception):
    """The model could not be used at all."""


class LLMTimeout(LLMError):
    pass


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
    raise LLMError(f"Unknown LLM_PROVIDER {provider!r}: use ollama or bedrock")
