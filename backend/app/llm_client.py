"""Client for an OpenAI-compatible Chat Completions API (Groq by default).

We call the REST API directly with httpx instead of a vendor SDK:
- one small dependency, and the same code works for Groq and OpenRouter
  (only LLM_BASE_URL / LLM_MODEL change in `.env`),
- easy to mock in tests (the agent depends on the `LLMClient` protocol).

Provider errors are translated into our own exceptions so the agent and the
API layer can return clear messages (rate limit, API unavailable, bad key).
"""

import logging
from typing import Protocol

import httpx

from .config import Settings

logger = logging.getLogger("llm")


class LLMError(Exception):
    """Base class for LLM provider errors."""


class LLMUnavailableError(LLMError):
    """Network error, timeout or 5xx from the provider."""


class LLMRateLimitError(LLMError):
    def __init__(self, retry_after: float | None = None):
        self.retry_after = retry_after
        super().__init__("LLM rate limit exceeded")


class LLMAuthError(LLMError):
    """Missing or invalid API key."""


class LLMInvalidOutputError(LLMError):
    """Provider rejected the generation because it was not valid JSON (Groq JSON mode
    returns HTTP 400 `json_validate_failed`). The agent treats it like invalid JSON
    and sends a repair prompt."""

    def __init__(self, failed_generation: str = ""):
        self.failed_generation = failed_generation
        super().__init__("model produced invalid JSON")


class LLMClient(Protocol):
    def chat(self, messages: list[dict[str, str]]) -> str:
        """Send chat messages, return the assistant's text content."""
        ...


class OpenAICompatibleClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        # `transport` lets tests inject httpx.MockTransport (no network needed).
        self._http = httpx.Client(
            base_url=settings.llm_base_url.rstrip("/"),
            timeout=settings.llm_timeout_seconds,
            transport=transport,
        )

    def chat(self, messages: list[dict[str, str]]) -> str:
        if not self.settings.llm_api_key:
            raise LLMAuthError("LLM_API_KEY is not set — copy .env.example to .env")

        payload: dict = {
            "model": self.settings.llm_model,
            "messages": messages,
            "temperature": 0,  # deterministic parsing, no creativity needed
            "max_completion_tokens": 1024,
            # API-level JSON mode — in addition to the JSON prompt
            "response_format": {"type": "json_object"},
        }
        if self.settings.llm_reasoning_effort:
            payload["reasoning_effort"] = self.settings.llm_reasoning_effort

        try:
            resp = self._http.post(
                "/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.settings.llm_api_key}"},
            )
        except httpx.TimeoutException as e:
            raise LLMUnavailableError("LLM API timed out") from e
        except httpx.HTTPError as e:
            raise LLMUnavailableError(f"cannot reach LLM API: {e.__class__.__name__}") from e

        if resp.status_code == 429:
            retry_after = resp.headers.get("retry-after")
            try:
                seconds = float(retry_after) if retry_after else None
            except ValueError:
                seconds = None
            raise LLMRateLimitError(seconds)
        if resp.status_code in (401, 403):
            raise LLMAuthError("LLM API rejected the API key")
        if resp.status_code == 400:
            body = _safe_json(resp)
            error = body.get("error", {}) if isinstance(body, dict) else {}
            if error.get("code") == "json_validate_failed":
                raise LLMInvalidOutputError(error.get("failed_generation", ""))
            logger.error("LLM API 400: %s", resp.text[:500])
            raise LLMUnavailableError(f"LLM API bad request: {error.get('message', 'unknown')}")
        if resp.status_code >= 400:
            raise LLMUnavailableError(f"LLM API error HTTP {resp.status_code}")

        body = _safe_json(resp)
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMUnavailableError("unexpected LLM API response shape") from e
        return content or ""


def _safe_json(resp: httpx.Response) -> dict:
    try:
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}
