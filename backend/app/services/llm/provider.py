"""Async client for any OpenAI-compatible chat endpoint (Gemini and Groq both offer one).
POST {LLM_BASE_URL}/chat/completions, Bearer auth. No provider is called at import time; nothing is read from the
environment until `LLMClient.from_settings()`. The key is only placed in the Authorization header: it is not stored
in results, exceptions or logs.

Retries: 429 and 5xx, exponential backoff with jitter, Retry-After honoured, at most LLM_MAX_RETRIES retries.
401/403 and other 4xx, timeouts and bad bodies are never retried."""

import asyncio
import logging
import random
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.services.llm.errors import (
    LLMAuthError,
    LLMBadResponse,
    LLMConnectionError,
    LLMNotConfigured,
    LLMProviderError,
    LLMRateLimited,
    LLMRequestRefused,
    LLMTimeout,
)

log = logging.getLogger(__name__)

BACKOFF_BASE_S = 0.5
BACKOFF_CAP_S = 30.0
RETRY_AFTER_CAP_S = 60.0


@dataclass(frozen=True)
class LLMResult:
    text: str
    model: str
    latency_ms: int  # whole call, retries and waits included
    usage: dict[str, Any] | None = None  # as returned by the provider, if present
    attempts: int = 1


class LLMClient:
    def __init__(self, base_url: str = "", api_key: str = "", model: str = "", *, timeout_s: float = 30,
                 max_retries: int = 3, max_output_tokens: int = 700,
                 transport: httpx.AsyncBaseTransport | None = None,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
                 jitter: Callable[[], float] = random.random):
        self.base_url, self.model = base_url.strip().rstrip("/"), model.strip()
        self._api_key = api_key.strip()
        self.timeout_s, self.max_retries, self.max_output_tokens = timeout_s, max(0, max_retries), max_output_tokens
        self._transport, self._sleep, self._jitter = transport, sleep, jitter

    @classmethod
    def from_settings(cls, settings: Settings | None = None, **kwargs: Any) -> "LLMClient":
        s = settings or get_settings()
        return cls(s.llm_base_url, s.llm_api_key.get_secret_value(), s.llm_model, timeout_s=s.llm_timeout_s,
                   max_retries=s.llm_max_retries, max_output_tokens=s.llm_max_output_tokens, **kwargs)

    def __repr__(self) -> str:  # never show the key
        return f"LLMClient(base_url={self.base_url!r}, model={self.model!r}, key={'set' if self._api_key else 'unset'})"

    def is_configured(self) -> bool:
        return bool(self.base_url and self._api_key and self.model)

    def _missing(self) -> list[str]:
        return [name for name, value in (("LLM_BASE_URL", self.base_url), ("LLM_API_KEY", self._api_key),
                                         ("LLM_MODEL", self.model)) if not value]

    def _clean(self, text: object, limit: int = 200) -> str:
        """Provider text for an error message: key removed, bounded."""
        value = str(text).replace("\n", " ")
        if self._api_key:
            value = value.replace(self._api_key, "[redacted]")
        return value[:limit]

    def _backoff(self, retry: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, RETRY_AFTER_CAP_S)
        return min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** retry) * (0.5 + 0.5 * self._jitter())

    @staticmethod
    def _retry_after(response: httpx.Response) -> float | None:
        raw = response.headers.get("retry-after")
        try:
            return max(0.0, float(raw)) if raw is not None else None
        except ValueError:
            return None  # an HTTP-date form is ignored; normal backoff applies

    def _provider_message(self, response: httpx.Response) -> str:
        try:
            error = response.json().get("error")
            text = error.get("message") if isinstance(error, dict) else error
        except Exception:  # noqa: BLE001 - body is not JSON: report the status only
            text = None
        return f": {self._clean(text)}" if text else ""

    async def complete(self, messages: Sequence[Mapping[str, str]], *, max_tokens: int | None = None) -> LLMResult:
        if not self.is_configured():
            raise LLMNotConfigured(f"LLM is not configured: set {', '.join(self._missing())}.")
        body = {"model": self.model, "messages": [dict(m) for m in messages],
                "max_tokens": max_tokens or self.max_output_tokens}
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        started = time.perf_counter()
        async with httpx.AsyncClient(transport=self._transport, timeout=self.timeout_s) as http:
            for retry in range(self.max_retries + 1):
                try:
                    response = await http.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
                except httpx.TimeoutException:
                    raise LLMTimeout(f"The LLM provider did not answer within {self.timeout_s:g}s.") from None
                except httpx.HTTPError as error:
                    raise LLMConnectionError(f"Network error talking to the LLM provider ({type(error).__name__}).") from None
                status = response.status_code
                if status == 429 or status >= 500:
                    retry_after = self._retry_after(response)
                    if retry < self.max_retries:
                        delay = self._backoff(retry, retry_after)
                        log.warning("LLM provider returned %s; retry %s/%s in %.1fs", status, retry + 1,
                                    self.max_retries, delay)
                        await self._sleep(delay)
                        continue
                    detail = self._provider_message(response)
                    if status == 429:
                        raise LLMRateLimited(f"Rate limited by the LLM provider (HTTP 429) after "
                                             f"{self.max_retries} retries{detail}", retry_after)
                    raise LLMProviderError(f"LLM provider error (HTTP {status}) after {self.max_retries} retries{detail}")
                if status in (401, 403):
                    raise LLMAuthError(f"The LLM provider rejected the API key (HTTP {status}){self._provider_message(response)}")
                if status >= 400:
                    raise LLMRequestRefused(f"The LLM provider refused the request (HTTP {status}){self._provider_message(response)}")
                return self._parse(response, int((time.perf_counter() - started) * 1000), retry + 1)
        raise AssertionError("unreachable")  # pragma: no cover

    def _parse(self, response: httpx.Response, latency_ms: int, attempts: int) -> LLMResult:
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
        except Exception:  # noqa: BLE001 - any shape problem is one error type
            raise LLMBadResponse("The LLM provider returned a body that is not a chat completion.") from None
        if not isinstance(text, str) or not text.strip():
            raise LLMBadResponse("The LLM provider returned an empty answer.")
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
        model = data.get("model") if isinstance(data.get("model"), str) else self.model
        return LLMResult(text=text, model=model, latency_ms=latency_ms, usage=usage, attempts=attempts)
