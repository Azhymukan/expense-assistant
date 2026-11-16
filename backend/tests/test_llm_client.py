"""LLM client error mapping, tested with httpx.MockTransport (no network)."""

import json

import httpx
import pytest

from app.config import Settings
from app.llm_client import (
    LLMAuthError,
    LLMInvalidOutputError,
    LLMRateLimitError,
    LLMUnavailableError,
    OpenAICompatibleClient,
)

MESSAGES = [{"role": "user", "content": "hi"}]


def client_with(handler, **overrides) -> OpenAICompatibleClient:
    settings = Settings(_env_file=None, llm_api_key="test-key", **overrides)
    return OpenAICompatibleClient(settings, transport=httpx.MockTransport(handler))


def test_success_sends_json_mode_and_model():
    seen = {}

    def handler(request: httpx.Request):
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"intent":"x"}'}}]})

    out = client_with(handler, llm_model="my-model").chat(MESSAGES)
    assert out == '{"intent":"x"}'
    assert seen["body"]["model"] == "my-model"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["temperature"] == 0
    assert seen["auth"] == "Bearer test-key"


def test_reasoning_effort_is_optional():
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    client_with(handler, llm_reasoning_effort="").chat(MESSAGES)
    assert "reasoning_effort" not in seen["body"]


def test_rate_limit():
    def handler(request):
        return httpx.Response(429, headers={"retry-after": "7"}, json={"error": {}})

    with pytest.raises(LLMRateLimitError) as exc:
        client_with(handler).chat(MESSAGES)
    assert exc.value.retry_after == 7


def test_server_error_is_unavailable():
    with pytest.raises(LLMUnavailableError):
        client_with(lambda r: httpx.Response(503)).chat(MESSAGES)


def test_timeout_is_unavailable():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMUnavailableError):
        client_with(handler).chat(MESSAGES)


def test_connection_error_is_unavailable():
    def handler(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(LLMUnavailableError):
        client_with(handler).chat(MESSAGES)


def test_bad_key():
    with pytest.raises(LLMAuthError):
        client_with(lambda r: httpx.Response(401)).chat(MESSAGES)


def test_missing_key_fails_without_calling_api():
    settings = Settings(_env_file=None, llm_api_key="")
    with pytest.raises(LLMAuthError):
        OpenAICompatibleClient(settings).chat(MESSAGES)


def test_groq_json_validate_failed():
    def handler(request):
        return httpx.Response(
            400,
            json={"error": {"code": "json_validate_failed", "failed_generation": "{oops"}},
        )

    with pytest.raises(LLMInvalidOutputError) as exc:
        client_with(handler).chat(MESSAGES)
    assert exc.value.failed_generation == "{oops"


def test_unexpected_response_shape():
    with pytest.raises(LLMUnavailableError):
        client_with(lambda r: httpx.Response(200, json={"foo": 1})).chat(MESSAGES)
