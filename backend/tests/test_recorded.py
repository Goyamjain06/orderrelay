"""The hosted demo replays real model output. It must never make any up."""

import pytest

from app import sample
from app.convert import SYSTEM_PROMPT, Clarification, Conversion, convert
from app.llm import RecordedProvider, get_provider, prompt_hash
from app.main import app
from tests.helpers import count


@pytest.fixture
def recorded(client):
    app.dependency_overrides[get_provider] = RecordedProvider
    yield client
    app.dependency_overrides.clear()


def test_every_example_is_recorded_with_the_current_prompt():
    provider = RecordedProvider()
    assert tuple(provider.answers) == sample.EXAMPLES
    assert provider.model == "qwen3:8b" and provider.recorded_at.startswith("20")
    assert provider.prompt == prompt_hash(SYSTEM_PROMPT, Conversion.model_json_schema()), (
        "the prompt changed: run python -m app.record again")


def test_recordings_go_through_the_normal_checks():
    results = [convert(english, RecordedProvider()) for english in sample.EXAMPLES]
    assert [isinstance(r, Clarification) for r in results] == [False] * 4 + [True]


def test_a_recorded_rule_is_only_a_labelled_draft(recorded):
    response = recorded.post("/rules", json={**sample.RULE, "written_by": "Author"})
    assert response.status_code == 201
    rule = response.json()
    assert (rule["status"], rule["llm_provider"], rule["llm_model"]) == (
        "draft", "recorded", "qwen3:8b")
    path = f"/rules/{rule['rule_id']}/versions/1"
    assert recorded.post(f"{path}/approve", json={"approved_by": "A"}).status_code == 409


@pytest.mark.parametrize("text", ["Accept everything", sample.RULE["text"] + " Please."])
def test_other_text_is_refused_plainly(recorded, text):
    response = recorded.post("/rules", json={"name": "x", "text": text, "written_by": "Author"})
    assert response.status_code == 422
    assert "Live conversion runs only in the local version" in response.json()["detail"]
    assert count("rules") == 0


def test_the_page_knows_what_is_recorded(client, monkeypatch):
    assert client.get("/sample").json()["recorded"] is None
    monkeypatch.setenv("LLM_PROVIDER", "recorded")
    shown = client.get("/sample").json()["recorded"]
    assert (shown["model"], tuple(shown["examples"])) == ("qwen3:8b", sample.EXAMPLES)
