"""The two providers. Bedrock is tested with a fake client only, never real AWS."""

import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from botocore.exceptions import ClientError, ReadTimeoutError

from app.llm import (
    BedrockProvider, LLMError, LLMTimeout, OllamaProvider, get_provider,
)

SCHEMA = {"type": "object"}
MESSAGES = [{"role": "user", "content": "hello"}]


@contextmanager
def ollama_server(status=200, body=None, delay=0):
    """A tiny HTTP server that looks like Ollama. Yields (url, requests seen)."""
    seen = []
    reply = json.dumps(body or {"message": {"content": '{"ok": true}'}}).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            size = int(self.headers["Content-Length"])
            seen.append((self.path, json.loads(self.rfile.read(size))))
            time.sleep(delay)
            try:
                self.send_response(status)
                self.end_headers()
                self.wfile.write(reply)
            except BrokenPipeError:
                pass  # the client gave up waiting

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", seen
    finally:
        server.shutdown()
        server.server_close()


def test_ollama_request_and_answer():
    with ollama_server() as (url, seen):
        answer = OllamaProvider(url, "m", 5).generate("sys", MESSAGES, SCHEMA)
    assert answer == '{"ok": true}'
    [(path, body)] = seen
    assert path == "/api/chat"
    assert body["messages"] == [{"role": "system", "content": "sys"}, *MESSAGES]
    assert (body["format"], body["think"], body["stream"]) == (SCHEMA, False, False)
    assert body["options"]["temperature"] == 0


def test_ollama_timeout():
    with ollama_server(delay=0.5) as (url, _):
        with pytest.raises(LLMTimeout, match="0.1s"):
            OllamaProvider(url, "m", 0.1).generate("s", MESSAGES, SCHEMA)


def test_ollama_errors_are_clear():
    with ollama_server(404, {"error": "model 'm' not found"}) as (url, _):
        with pytest.raises(LLMError, match="not found"):
            OllamaProvider(url, "m", 5).generate("s", MESSAGES, SCHEMA)
    with pytest.raises(LLMError, match="ConnectError"):  # the server is gone now
        OllamaProvider(url, "m", 5).generate("s", MESSAGES, SCHEMA)


class FakeBedrock:
    def __init__(self, result):
        self.result, self.request = result, None

    def converse(self, **request):
        self.request = request
        if isinstance(self.result, Exception):
            raise self.result
        return {"output": {"message": {"content": self.result}}}


def test_bedrock_request_and_answer():
    client = FakeBedrock([{"toolUse": {"name": "save_answer", "input": {"ok": True}}}])
    answer = BedrockProvider("m", 5, client).generate("sys", MESSAGES, SCHEMA)
    assert json.loads(answer) == {"ok": True}
    request = client.request
    assert request["modelId"] == "m"
    assert request["system"] == [{"text": "sys"}]
    assert request["messages"] == [{"role": "user", "content": [{"text": "hello"}]}]
    assert request["inferenceConfig"]["temperature"] == 0
    [tool] = request["toolConfig"]["tools"]
    assert tool["toolSpec"]["inputSchema"] == {"json": SCHEMA}
    assert request["toolConfig"]["toolChoice"] == {"tool": {"name": "save_answer"}}


def test_bedrock_request_matches_the_real_aws_api_definition():
    """botocore checks our parameters against its own copy of the API, offline."""
    import boto3
    from botocore.stub import Stubber

    client = boto3.client("bedrock-runtime", region_name="us-east-1",
                          aws_access_key_id="x", aws_secret_access_key="x")
    with Stubber(client) as stub:
        stub.add_response("converse", {
            "output": {"message": {"role": "assistant", "content": [
                {"toolUse": {"toolUseId": "1", "name": "save_answer", "input": {"ok": True}}},
            ]}},
            "stopReason": "tool_use",
            "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
            "metrics": {"latencyMs": 1},
        })
        answer = BedrockProvider("m", 5, client).generate("sys", MESSAGES, SCHEMA)
    assert json.loads(answer) == {"ok": True}


@pytest.mark.parametrize("error, expected", [
    (ReadTimeoutError(endpoint_url="x"), LLMTimeout),
    (ClientError({"Error": {"Code": "AccessDenied", "Message": "no"}}, "Converse"), LLMError),
])
def test_bedrock_errors(error, expected):
    with pytest.raises(expected):
        BedrockProvider("m", 5, FakeBedrock(error)).generate("s", MESSAGES, SCHEMA)


def test_provider_is_chosen_by_env(monkeypatch):
    for name in ("LLM_PROVIDER", "OLLAMA_MODEL", "LLM_TIMEOUT_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    default = get_provider()
    assert (default.name, default.model, default.timeout) == ("ollama", "qwen3:8b", 180)

    monkeypatch.setenv("OLLAMA_MODEL", "qwen3:4b")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "20")
    assert (get_provider().model, get_provider().timeout) == ("qwen3:4b", 20)

    monkeypatch.setenv("LLM_PROVIDER", "bedrock")
    monkeypatch.delenv("BEDROCK_MODEL_ID", raising=False)
    with pytest.raises(LLMError, match="BEDROCK_MODEL_ID"):
        get_provider()
    monkeypatch.setenv("BEDROCK_MODEL_ID", "some-model")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    assert (get_provider().name, get_provider().model) == ("bedrock", "some-model")

    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    assert (get_provider().name, get_provider().model) == ("recorded", "qwen3:8b")

    monkeypatch.setenv("LLM_PROVIDER", "other")
    with pytest.raises(LLMError, match="other"):
        get_provider()
