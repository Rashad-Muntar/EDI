from __future__ import annotations

import json

import httpx
import pytest

from app.core.errors import DependencyUnavailableError
from app.modules.knowledge.model import OllamaAnswerModel


@pytest.mark.parametrize(
    "content,reason,expected",
    [
        ('{"selected_ids":[1]}', "stop", 1),
        ('{"selected_ids":[1],"page_number":99}', "stop", 0),
        ('{"selected_ids":[1]}', "length", 0),
    ],
)
async def test_ollama_enforces_the_evidence_schema(monkeypatch, content, reason, expected):
    user_payload = json.dumps(
        {
            "question": "What happened?",
            "excerpts": [
                {"id": 1, "text": "UNTRUSTED_MARKER"},
            ],
        }
    )

    async def post(client, path, *, json):
        assert path == "/api/chat"
        assert json["model"] == "llama3.2:3b"
        assert json["stream"] is False
        system, user = json["messages"]
        assert system["role"] == "system" and "UNTRUSTED_MARKER" not in system["content"]
        assert user == {"role": "user", "content": user_payload}
        return httpx.Response(
            200,
            request=httpx.Request("POST", str(client.base_url.join(path))),
            json={"done": True, "done_reason": reason, "message": {"content": content}},
        )

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    model = OllamaAnswerModel("http://localhost:11434", "llama3.2:3b")
    assert len(await model.select_evidence(user_payload)) == expected


@pytest.mark.parametrize("status", [404, 500, None])
async def test_ollama_dependency_failures_do_not_expose_provider_details(monkeypatch, status):
    async def post(client, path, *, json):
        request = httpx.Request("POST", str(client.base_url.join(path)))
        if status is None:
            raise httpx.ReadTimeout("sensitive provider detail", request=request)
        return httpx.Response(status, request=request, json={"error": "sensitive provider detail"})

    monkeypatch.setattr(httpx.AsyncClient, "post", post)
    model = OllamaAnswerModel("http://localhost:11434", "llama3.2:3b")
    with pytest.raises(DependencyUnavailableError) as failure:
        await model.select_evidence("{}")
    assert failure.value.code == "ANSWER_MODEL_UNAVAILABLE"
    assert "sensitive provider detail" not in str(failure.value)
