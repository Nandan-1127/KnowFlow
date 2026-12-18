"""LLM client against a mocked HTTP transport. No network, no database, no real key."""

import json
import logging
import subprocess
import sys

import httpx
import pytest

from app.core.config import Settings
from app.services.llm.errors import (
    LLMAuthError,
    LLMBadResponse,
    LLMError,
    LLMNotConfigured,
    LLMProviderError,
    LLMRateLimited,
    LLMTimeout,
)
from app.services.llm.provider import LLMClient

KEY = "sk-TEST-SECRET-0123456789"
OK = {"model": "served-model", "choices": [{"message": {"content": "hello"}}],
      "usage": {"prompt_tokens": 3, "completion_tokens": 1}}


class Mock:
    """Plays a list of responses (or exceptions) in order and records requests and sleeps."""

    def __init__(self, *script):
        self.script, self.requests, self.sleeps = list(script), [], []

    def transport(self):
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            item = self.script.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return httpx.MockTransport(handler)

    async def sleep(self, seconds: float):
        self.sleeps.append(seconds)


def client(mock: Mock, **kw) -> LLMClient:
    kw.setdefault("max_retries", 3)
    return LLMClient("https://llm.example/v1/", KEY, "some-model", transport=mock.transport(), sleep=mock.sleep,
                     jitter=lambda: 1.0, **kw)


def resp(status: int, body=None, headers=None) -> httpx.Response:
    return httpx.Response(status, json=body if body is not None else {}, headers=headers)


MSG = [{"role": "user", "content": "hi"}]


async def test_success_request_shape_and_result():
    m = Mock(resp(200, OK))
    out = await client(m).complete(MSG, max_tokens=50)
    assert (out.text, out.model, out.usage, out.attempts) == ("hello", "served-model", OK["usage"], 1)
    assert isinstance(out.latency_ms, int) and out.latency_ms >= 0
    req = m.requests[0]
    assert str(req.url) == "https://llm.example/v1/chat/completions"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert json.loads(req.content) == {"model": "some-model", "messages": MSG, "max_tokens": 50}


async def test_default_max_tokens_and_missing_usage():
    m = Mock(resp(200, {"choices": [{"message": {"content": "x"}}]}))
    out = await client(m, max_output_tokens=700).complete(MSG)
    assert json.loads(m.requests[0].content)["max_tokens"] == 700
    assert out.usage is None and out.model == "some-model"


async def test_429_then_success_honours_retry_after():
    m = Mock(resp(429, {"error": {"message": "slow down"}}, {"Retry-After": "2"}), resp(200, OK))
    out = await client(m).complete(MSG)
    assert out.text == "hello" and out.attempts == 2 and m.sleeps == [2.0]


async def test_5xx_backoff_is_exponential_with_jitter():
    m = Mock(resp(503), resp(500), resp(200, OK))
    await client(m).complete(MSG)
    assert m.sleeps == [0.5, 1.0]  # jitter fixed at 1.0 here: base * 2**retry
    m2 = Mock(resp(503), resp(200, OK))
    c = LLMClient("https://x/v1", KEY, "m", transport=m2.transport(), sleep=m2.sleep, jitter=lambda: 0.0)
    await c.complete(MSG)
    assert m2.sleeps == [0.25]  # lowest jitter = half of the base


async def test_429_until_the_limit():
    m = Mock(*[resp(429, {"error": {"message": "quota"}}) for _ in range(3)])
    with pytest.raises(LLMRateLimited) as info:
        await client(m, max_retries=2).complete(MSG)
    assert len(m.requests) == 3 and len(m.sleeps) == 2 and "quota" in str(info.value)


async def test_5xx_until_the_limit_is_a_provider_error():
    m = Mock(resp(502), resp(502))
    with pytest.raises(LLMProviderError):
        await client(m, max_retries=1).complete(MSG)
    assert len(m.requests) == 2


async def test_zero_retries_means_one_try():
    m = Mock(resp(429))
    with pytest.raises(LLMRateLimited):
        await client(m, max_retries=0).complete(MSG)
    assert len(m.requests) == 1 and m.sleeps == []


async def test_timeout_is_typed_and_not_retried():
    m = Mock(httpx.ReadTimeout("took too long"))
    with pytest.raises(LLMTimeout):
        await client(m).complete(MSG)
    assert len(m.requests) == 1


async def test_network_failure_is_a_provider_error():
    with pytest.raises(LLMProviderError):
        await client(Mock(httpx.ConnectError("refused"))).complete(MSG)


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_failure_is_not_retried(status):
    m = Mock(resp(status, {"error": {"message": f"bad key {KEY}"}}))
    with pytest.raises(LLMAuthError) as info:
        await client(m).complete(MSG)
    assert len(m.requests) == 1 and m.sleeps == [] and KEY not in str(info.value)


async def test_other_4xx_is_not_retried():
    m = Mock(resp(400, {"error": {"message": "unknown model"}}))
    with pytest.raises(LLMBadResponse, match="400"):
        await client(m).complete(MSG)
    assert len(m.requests) == 1


@pytest.mark.parametrize("response", [
    httpx.Response(200, content=b"<html>not json</html>"),
    resp(200, {"choices": []}),
    resp(200, {"choices": [{"message": {}}]}),
    resp(200, {"choices": [{"message": {"content": "  "}}]}),
    resp(200, {"unexpected": True}),
])
async def test_malformed_body_is_a_bad_response(response):
    with pytest.raises(LLMBadResponse):
        await client(Mock(response)).complete(MSG)


async def test_not_configured_names_the_missing_variables_only():
    with pytest.raises(LLMNotConfigured) as info:
        await LLMClient("https://x/v1", KEY, "").complete(MSG)
    assert "LLM_MODEL" in str(info.value) and "LLM_API_KEY" not in str(info.value) and KEY not in str(info.value)


async def test_key_absent_from_every_error_string_log_and_repr(caplog):
    caplog.set_level(logging.DEBUG)
    echo = {"error": {"message": f"invalid key {KEY}"}}
    cases = [(resp(429, echo), LLMRateLimited), (resp(500, echo), LLMProviderError), (resp(401, echo), LLMAuthError),
             (resp(400, echo), LLMBadResponse), (httpx.Response(200, content=KEY.encode()), LLMBadResponse),
             (httpx.ReadTimeout(KEY), LLMTimeout), (httpx.ConnectError(KEY), LLMProviderError)]
    texts = []
    for item, expected in cases:
        c = client(Mock(*([item] * 4)), max_retries=1)
        with pytest.raises(expected) as info:
            await c.complete(MSG)
        texts += [str(info.value), repr(info.value)]
        assert info.value.__cause__ is None  # no chained exception carrying request details
        texts.append(repr(c))
    texts += [r.getMessage() for r in caplog.records]
    assert caplog.records  # the retry warnings were produced
    assert all(KEY not in t for t in texts)
    assert issubclass(LLMNotConfigured, LLMError)


def test_settings_secret_never_printed_and_defaults():
    s = Settings(_env_file=None, llm_api_key=KEY)
    assert KEY not in repr(s) and KEY not in str(s)
    d = Settings(_env_file=None)
    assert (d.llm_timeout_s, d.llm_max_retries, d.llm_max_output_tokens, d.llm_model) == (30, 3, 700, "")


def test_unconfigured_with_no_env_and_import_does_not_raise():
    code = ("import app.services.llm.provider as p; from app.core.config import Settings; "
            "c = p.LLMClient.from_settings(Settings(_env_file=None)); print(c.is_configured())")
    env = {"PATH": "/usr/bin:/bin"}  # no LLM_* variables at all
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stderr[-300:]
    assert out.stdout.strip() == "False"


def test_is_configured_needs_all_three():
    assert LLMClient("u", "k", "m").is_configured()
    assert not LLMClient("", "k", "m").is_configured()
    assert not LLMClient("u", "", "m").is_configured()
    assert not LLMClient("u", "k", "").is_configured()
