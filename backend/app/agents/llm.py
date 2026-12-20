"""LLM access with the error handling that Groq's limits need."""

import os
import random
import time

from langchain.chat_models import init_chat_model

from app.core.config import settings


class LLMQuotaError(RuntimeError):
    """The daily quota is used up. Waiting a minute does not help."""


class RequestTooLarge(RuntimeError):
    """The prompt is larger than the model or plan allows."""


class InvalidToolCall(RuntimeError):
    """The provider refused the model's tool call."""

    def __init__(self, text, generation=None):
        super().__init__(text)
        self.generation = generation  # What the model wanted to call.


def get_llm():
    provider = settings.LLM_PROVIDER.lower()

    providers = {
        "groq": ("GROQ_API_KEY", settings.GROQ_API_KEY),
        "openai": ("OPENAI_API_KEY", settings.OPENAI_API_KEY),
        "google_genai": ("GOOGLE_API_KEY", settings.GOOGLE_API_KEY),
        "anthropic": ("ANTHROPIC_API_KEY", settings.ANTHROPIC_API_KEY),
    }

    env_name, api_key = providers.get(provider, (None, None))

    if not api_key:
        raise ValueError(
            f"API key for provider '{provider}' is missing "
            "or the provider is unsupported."
        )

    os.environ[env_name] = api_key

    extra = {}
    if provider == "groq" and "gpt-oss" in settings.LLM_MODEL:
        # Reasoning counts towards max_tokens. Too much of it cuts off the
        # tool call and uses up the per-minute limit.
        extra["reasoning_effort"] = settings.LLM_REASONING_EFFORT

    return init_chat_model(
        **extra,
        model=settings.LLM_MODEL,
        model_provider=provider,
        temperature=settings.LLM_TEMPERATURE,
        max_tokens=settings.LLM_MAX_TOKENS,
        max_retries=0,  # call_model() below does the waiting.
    )


def _error_details(exc):
    response = getattr(exc, "response", None)
    status = getattr(exc, "status_code", None) or getattr(
        response, "status_code", None
    )
    body = getattr(exc, "body", None)
    error = body.get("error", body) if isinstance(body, dict) else {}
    code = error.get("code") if isinstance(error, dict) else None
    headers = getattr(response, "headers", None) or {}
    return status, code, headers


def _failed_generation(exc):
    body = getattr(exc, "body", None)
    if not isinstance(body, dict):
        return None
    error = body.get("error", body)
    return error.get("failed_generation") if isinstance(error, dict) else None


def call_model(llm, messages, emit=None, max_attempts=8):
    """Call the model. Wait for per-minute limits, explain daily ones."""

    for attempt in range(1, max_attempts + 1):
        try:
            return llm.invoke(messages)

        except Exception as exc:
            status, code, headers = _error_details(exc)
            text = str(exc)
            lowered = text.lower()

            if status == 413 or "request too large" in lowered:
                raise RequestTooLarge(text) from exc

            if code == "tool_use_failed" or "tool_use_failed" in lowered:
                raise InvalidToolCall(
                    text[:600], _failed_generation(exc)
                ) from exc

            rate_limited = status == 429 or "rate limit" in lowered

            if rate_limited and any(
                mark in lowered for mark in ("per day", "(tpd)", "(rpd)")
            ):
                raise LLMQuotaError(
                    "The LLM provider's daily limit is used up. Try again "
                    f"later or use a bigger plan. Details: {text[:300]}"
                ) from exc

            temporary = rate_limited or (status or 0) >= 500 or any(
                word in type(exc).__name__.lower()
                for word in ("connection", "timeout")
            )

            if not temporary or attempt == max_attempts:
                raise

            try:
                delay = float(headers.get("retry-after"))
            except (TypeError, ValueError):
                delay = 2.0 ** attempt

            delay = min(max(delay, 0.5), 90) + random.uniform(0, 0.3)

            if emit and delay > 5:
                emit("llm_wait", f"Waiting {delay:.0f}s for the LLM rate limit.")

            # Short naps, so that Stop works during a long wait.
            end = time.monotonic() + delay
            while time.monotonic() < end:
                getattr(emit, "check", lambda: None)()
                time.sleep(min(1, max(0, end - time.monotonic())))
