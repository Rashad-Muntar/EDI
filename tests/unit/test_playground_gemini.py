import json

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.errors import DependencyUnavailableError
from app.modules.knowledge import gemini
from app.modules.knowledge.model import OllamaAnswerModel
from app.modules.knowledge.router import get_answer_model


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"thought": True, "text": "reasoning"}, {"text": '{"selected_ids":[2]}'},
        ]}}]}, [2]),
        ({"candidates": [{"finishReason": "MAX_TOKENS"}]}, []),
        ({"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": '{"selected_ids":["2"]}'},
        ]}}]}, []),
        ({"promptFeedback": {"blockReason": "SAFETY"}}, []),
    ],
)
async def test_gemini_selects_only_validated_evidence(monkeypatch, body, expected):
    prompt = '{"question":"What does Birch exclude?","excerpts":[{"id":2,"text":"Test"}]}'

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == gemini.GENERATE_URL
        assert request.url.path.endswith("gemini-3.5-flash-lite:generateContent")
        assert request.headers["x-goog-api-key"] == "synthetic-test-key"
        data = json.loads(request.content)
        assert data["contents"][0]["parts"][0]["text"] == prompt
        assert data["generationConfig"]["responseMimeType"] == "application/json"
        return httpx.Response(200, json=body)

    monkeypatch.setattr(
        gemini, "AsyncClient", lambda **_: httpx.AsyncClient(transport=httpx.MockTransport(respond))
    )
    model = gemini.GeminiAnswerModel(SecretStr("synthetic-test-key"))
    assert await model.select_evidence(prompt) == expected


async def test_gemini_errors_hide_provider_details(monkeypatch):
    transport = httpx.MockTransport(
        lambda request: httpx.Response(429, text="provider detail and synthetic-test-key")
    )
    monkeypatch.setattr(gemini, "AsyncClient", lambda **_: httpx.AsyncClient(transport=transport))
    model = gemini.GeminiAnswerModel(SecretStr("synthetic-test-key"))
    with pytest.raises(DependencyUnavailableError) as exc:
        await model.select_evidence("{}")
    assert exc.value.code == "PLAYGROUND_GEMINI_UNAVAILABLE"
    assert "synthetic-test-key" not in str(exc.value)


def test_regular_generation_still_uses_ollama_with_a_gemini_key():
    settings = Settings(gemini_api_key=SecretStr("synthetic-test-key"))
    assert isinstance(get_answer_model(settings), OllamaAnswerModel)


def test_portfolio_generation_routes_to_gemini():
    settings = Settings(
        generation_provider="gemini", gemini_api_key=SecretStr("synthetic-test-key")
    )
    assert isinstance(get_answer_model(settings), gemini.GeminiAnswerModel)
