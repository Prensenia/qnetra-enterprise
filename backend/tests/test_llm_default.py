"""The triage path stays local unless an outside model is switched on (D7).

Provider keys used to be enough on their own, so victim text left the server on
every request. These tests prove both directions of the switch.
"""

import pytest

pytest.importorskip("httpx")


@pytest.fixture(scope="module")
def client():
    try:
        from fastapi.testclient import TestClient

        from app.main import app
    except Exception as exc:
        pytest.skip(f"backend could not start: {exc}")
    with TestClient(app) as test_client:
        yield test_client


class _FakeResponse:
    def __init__(self, content: str):
        self._content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {"choices": [{"message": {"content": self._content}}]}


def test_triage_makes_no_remote_call_while_the_llm_is_off(client, monkeypatch):
    from app.routers import citizen

    calls = []

    def refuse(*args, **_kwargs):
        calls.append(args)
        raise AssertionError("a remote call went out with the LLM off")

    monkeypatch.setattr(citizen.httpx, "post", refuse)
    monkeypatch.setattr(citizen, "LLM_ENABLED", False)
    monkeypatch.setenv("GROQ_API_KEY", "test-key-not-used")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-not-used")

    res = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert res.status_code == 200, res.text
    assert res.json()["source"] == "deterministic_rules"
    assert calls == []


def test_triage_labels_the_model_when_the_llm_is_on(client, monkeypatch):
    from app.routers import citizen

    calls = []

    def fake_post(*args, **_kwargs):
        calls.append(args)
        return _FakeResponse('{"reply": "from the model", "extracted_fields": {}, "suggested_quick_replies": []}')

    monkeypatch.setattr(citizen.httpx, "post", fake_post)
    monkeypatch.setattr(citizen, "LLM_ENABLED", True)
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")

    res = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert res.status_code == 200, res.text
    assert res.json()["source"] == "llm"
    assert len(calls) == 1


class _FakeGeminiResponse:
    def __init__(self, content: str):
        self._content = content

    def raise_for_status(self):
        return None

    def json(self):
        return {"candidates": [{"content": {"parts": [{"text": self._content}]}}]}


def test_triage_uses_a_gemini_key_when_groq_and_openai_are_empty(client, monkeypatch):
    from app.routers import citizen

    calls = []

    def fake_post(*args, **kwargs):
        calls.append(kwargs)
        return _FakeGeminiResponse('{"reply": "from gemini", "extracted_fields": {}, "suggested_quick_replies": []}')

    monkeypatch.setattr(citizen.httpx, "post", fake_post)
    monkeypatch.setattr(citizen, "LLM_ENABLED", True)
    monkeypatch.setattr(citizen, "enabled_provider_key", lambda: None)
    monkeypatch.setenv("GROQ_API_KEY", "")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    res = client.post("/api/v1/citizen/ai-helper", json={"message": "I lost 5000 rupees on UPI"})
    assert res.status_code == 200, res.text
    assert res.json()["source"] == "llm"
    assert len(calls) == 1
