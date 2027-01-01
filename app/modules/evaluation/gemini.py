from __future__ import annotations

from httpx import AsyncClient, HTTPError, Timeout
from pydantic import SecretStr
from pydantic import ValidationError as SchemaError

from app.core.errors import DependencyUnavailableError
from app.modules.knowledge.model import SYSTEM_PROMPT, EvidenceSelections

MODEL = "gemini-3.5-flash-lite"
GENERATE_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"


class GeminiPlaygroundModel:
    def __init__(self, api_key: SecretStr) -> None:
        self.api_key = api_key

    async def select_evidence(self, input_json: str) -> list[int]:
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": input_json}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
                "responseJsonSchema": EvidenceSelections.model_json_schema(),
                "maxOutputTokens": 1024,
            },
        }
        try:
            async with AsyncClient(timeout=Timeout(30, connect=5), trust_env=False) as client:
                response = await client.post(
                    GENERATE_URL,
                    headers={"x-goog-api-key": self.api_key.get_secret_value().strip()},
                    json=payload,
                )
                response.raise_for_status()
            candidates = response.json().get("candidates", [])
            if not candidates or candidates[0].get("finishReason") != "STOP":
                return []
            parts = candidates[0]["content"]["parts"]
            content = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        except (HTTPError, ValueError, KeyError, TypeError, AttributeError):
            raise DependencyUnavailableError(
                "Gemini is unavailable for the RAG playground.",
                code="PLAYGROUND_GEMINI_UNAVAILABLE",
            ) from None

        try:
            return EvidenceSelections.model_validate_json(content).selected_ids
        except SchemaError:
            return []
