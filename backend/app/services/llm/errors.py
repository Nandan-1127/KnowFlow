"""Typed LLM errors. Messages never contain the API key (nor request headers); see provider._clean."""


class LLMError(Exception):
    """Base class of every error raised by the LLM client."""


class LLMNotConfigured(LLMError):
    """LLM_BASE_URL, LLM_API_KEY or LLM_MODEL is not set."""


class LLMAuthError(LLMError):
    """HTTP 401/403: the provider rejected the key. Not retried."""


class LLMRateLimited(LLMError):
    """HTTP 429 still returned after the allowed retries."""

    def __init__(self, message: str, retry_after_s: float | None = None):
        super().__init__(message)
        self.retry_after_s = retry_after_s


class LLMTimeout(LLMError):
    """The request exceeded LLM_TIMEOUT_S. Not retried."""


class LLMBadResponse(LLMError):
    """The provider answered, but not with a usable chat completion (bad JSON, no text), or another 4xx."""


class LLMRequestRefused(LLMBadResponse):
    """HTTP 4xx other than 401/403/429 (for example an unknown model name). Not retried."""


class LLMProviderError(LLMError):
    """HTTP 5xx after the allowed retries, or a network failure."""


class LLMConnectionError(LLMProviderError):
    """No HTTP response at all: the provider could not be reached."""


class LLMOutputError(LLMError):
    """The model answered, but its text is not the JSON we asked for (also after the one repair call)."""


class JudgeParseError(LLMOutputError):
    """The judge reply has no usable 1-5 score."""
