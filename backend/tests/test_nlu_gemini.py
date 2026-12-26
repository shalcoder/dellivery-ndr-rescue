from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.conversations.nlu import GEMINI_RESPONSE_SCHEMA, parse_customer_turn
from app.core.config import get_settings


def _assert_no_forbidden_schema_keywords(node: Any) -> None:
    if isinstance(node, dict):
        assert "$defs" not in node
        assert "anyOf" not in node
        assert "oneOf" not in node
        if "type" in node:
            assert node["type"] in ("OBJECT", "ARRAY", "STRING", "INTEGER", "NUMBER", "BOOLEAN")
        for val in node.values():
            _assert_no_forbidden_schema_keywords(val)
    elif isinstance(node, list):
        for item in node:
            _assert_no_forbidden_schema_keywords(item)


@pytest.mark.asyncio
async def test_gemini_structured_output_masks_pii_and_restores_house_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "dummy-gemini-key-for-test")
    monkeypatch.setenv("LLM_MODEL", "gemini-2.5-flash")
    get_settings.cache_clear()

    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "intent": "address_update",
                                            "language": "en",
                                            "confidence": 0.92,
                                            "line1": "door [NUM] Indiranagar",
                                            "landmark": "Metro Station",
                                            "city": "Bengaluru",
                                            "pincode": "560038",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    raw_msg = "Drop at door 42B Indiranagar 560038 call 9876543210"

    try:
        parsed = await parse_customer_turn(
            raw_msg,
            current_state="AWAITING_RESPONSE",
            fallback_language="en",
            transport=transport,
        )
    finally:
        get_settings.cache_clear()

    # Request contract & OpenAPI-3.0-subset schema checks
    assert captured["url"].endswith("/models/gemini-2.5-flash:generateContent")
    assert captured["headers"].get("x-goog-api-key") == "dummy-gemini-key-for-test"
    gen_cfg = captured["body"]["generationConfig"]
    assert gen_cfg["responseMimeType"] == "application/json"
    assert gen_cfg["responseSchema"] == GEMINI_RESPONSE_SCHEMA
    _assert_no_forbidden_schema_keywords(gen_cfg["responseSchema"])

    # Outbound PII masking checks: phone and house number must NEVER reach Gemini
    outbound_text = captured["body"]["contents"][0]["parts"][0]["text"]
    assert "9876543210" not in outbound_text
    assert "******3210" in outbound_text
    assert "42B" not in outbound_text
    assert "door [NUM]" in outbound_text

    # Local restoration replaces [NUM] placeholder with real house number for TMS write
    assert parsed.source == "llm"
    assert parsed.intent == "address_update"
    assert parsed.line1 is not None
    assert "[NUM]" not in parsed.line1
    assert "42B" in parsed.line1
    assert parsed.landmark == "Metro Station"
    assert parsed.pincode == "560038"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure_mode", ["http_500", "timeout", "invalid_json"])
async def test_gemini_failures_fallback_cleanly_to_deterministic(
    monkeypatch: pytest.MonkeyPatch, failure_mode: str
) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "dummy-gemini-fallback-key")
    monkeypatch.setenv("LLM_API_KEY", "")
    get_settings.cache_clear()

    def handler(request: httpx.Request) -> httpx.Response:
        if failure_mode == "http_500":
            return httpx.Response(500, json={"error": {"message": "Internal error"}})
        if failure_mode == "timeout":
            raise httpx.ReadTimeout("Simulated Gemini timeout", request=request)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "{not-valid-json"}]}}]},
        )

    transport = httpx.MockTransport(handler)
    try:
        parsed = await parse_customer_turn(
            "Maybe later when I am free from work",
            current_state="AWAITING_RESPONSE",
            fallback_language="en",
            transport=transport,
        )
    finally:
        get_settings.cache_clear()

    assert parsed.source == "deterministic"
    assert parsed.intent == "unclear"
