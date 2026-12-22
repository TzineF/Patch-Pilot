"""Chat models for every supported provider, with patient retries for overload errors.

`make_chat_model` builds the LangChain chat model for the chosen provider
(Gemini, Anthropic Claude, OpenAI, or any OpenAI-compatible service).

During demand spikes providers answer with overload or rate-limit errors
(Gemini `503 UNAVAILABLE` / `429 RESOURCE_EXHAUSTED`, Claude `529
overloaded_error`, OpenAI `429`). The SDKs' own retries are quick and give up
within seconds, so a busy minute kills the whole run.

`ResilientLLM` wraps the chat model and, on those transient errors only,
waits with exponential backoff plus jitter (5s, 10s, 20s, 40s, 60s, ...) and
tries again. If every attempt fails and a fallback model is set, it repeats
the same schedule on the fallback model. Any other error (bad key, bad
request) is raised immediately.

It keeps the same `.invoke()` / `.bind_tools()` surface the graph uses.
"""
from __future__ import annotations

import contextvars
import random
import sys
import time
from typing import Any, Callable

TRANSIENT_CODES = {429, 500, 502, 503, 504, 529}  # 529: Anthropic "overloaded"
TRANSIENT_MARKERS = (
    "UNAVAILABLE", "RESOURCE_EXHAUSTED", "high demand", "overloaded",
    "Too Many Requests", "rate limit", "DEADLINE_EXCEEDED", "temporarily",
)

# Room for a full-file edit in one reply; Claude needs max_tokens set explicitly.
ANTHROPIC_MAX_TOKENS = 16000


def make_chat_model(provider: str, model: str, api_key: str, base_url: str = "", thinking_level: str = ""):
    """The LangChain chat model for one provider and model.

    Sampling settings (temperature etc.) are left at each provider's default
    on purpose: Gemini 3.x advises against changing them, and current Claude
    models reject them. Tool-calling history is passed back unmodified (full
    AIMessages), which keeps provider-specific parts such as Gemini thought
    signatures and Claude thinking blocks intact across the tool loop.
    """
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        kwargs: dict[str, Any] = {"model": model, "google_api_key": api_key}
        if thinking_level:
            kwargs["thinking_level"] = thinking_level
        return ChatGoogleGenerativeAI(**kwargs)
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic

        kwargs = {"model": model, "api_key": api_key, "max_tokens": ANTHROPIC_MAX_TOKENS}
        if base_url:
            kwargs["base_url"] = base_url
        return ChatAnthropic(**kwargs)
    if provider in ("openai", "openai-compatible"):
        from langchain_openai import ChatOpenAI

        kwargs = {"model": model, "api_key": api_key}
        if base_url:
            kwargs["base_url"] = base_url
        return ChatOpenAI(**kwargs)
    raise ValueError(f"Unknown LLM provider {provider!r}")


def is_transient(exc: BaseException) -> bool:
    """True for overload / rate-limit / gateway errors, anywhere in the cause chain."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        for attr in ("code", "status_code", "status"):
            value = getattr(exc, attr, None)
            if isinstance(value, int) and value in TRANSIENT_CODES:
                return True
        text = str(exc)
        if any(m.lower() in text.lower() for m in TRANSIENT_MARKERS):
            return True
        if any(f"{code} " in text[:12] or text.startswith(str(code)) for code in TRANSIENT_CODES):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


# The web API sets this per run so retry notices show up in the activity feed.
notify_hook: contextvars.ContextVar[Callable[[str], None] | None] = contextvars.ContextVar(
    "llm_notify_hook", default=None
)


def default_notify(message: str) -> None:
    hook = notify_hook.get()
    if hook is not None:
        hook(message)
    else:
        print(f"[llm] {message}", file=sys.stderr, flush=True)


class ResilientLLM:
    def __init__(
        self,
        make_model: Callable[[str], Any],
        models: list[str],
        attempts: int = 6,
        base_delay: float = 5.0,
        max_delay: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
        notify: Callable[[str], None] = default_notify,
        transform: Callable[[Any], Any] | None = None,
    ):
        self.make_model = make_model
        self.models = [m for m in models if m]
        self.attempts = max(1, attempts)
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.sleep = sleep
        self.notify = notify
        self.transform = transform or (lambda m: m)
        self._cache: dict[str, Any] = {}

    def _runnable(self, model: str):
        if model not in self._cache:
            self._cache[model] = self.transform(self.make_model(model))
        return self._cache[model]

    def bind_tools(self, tools, **kwargs) -> "ResilientLLM":
        parent = self.transform
        return ResilientLLM(
            self.make_model, self.models, self.attempts, self.base_delay, self.max_delay,
            self.sleep, self.notify, transform=lambda m: parent(m).bind_tools(tools, **kwargs),
        )

    def delay(self, attempt: int) -> float:
        wait = min(self.max_delay, self.base_delay * (2 ** attempt))
        return wait * random.uniform(0.8, 1.2)

    def invoke(self, messages, **kwargs):
        last: BaseException | None = None
        for index, model in enumerate(self.models):
            if index:
                self.notify(f"switching to fallback model {model}")
            for attempt in range(self.attempts):
                try:
                    return self._runnable(model).invoke(messages, **kwargs)
                except Exception as exc:  # noqa: BLE001
                    if not is_transient(exc):
                        raise
                    last = exc
                    if attempt == self.attempts - 1:
                        break
                    wait = self.delay(attempt)
                    self.notify(
                        f"{model} is busy ({type(exc).__name__}: {str(exc)[:80]}). "
                        f"Retrying in {wait:.0f}s (attempt {attempt + 2}/{self.attempts})"
                    )
                    self.sleep(wait)
        tried = ", ".join(self.models)
        raise RuntimeError(
            f"The model stayed overloaded after {self.attempts} attempts on {tried}. "
            "This is on the provider's side; wait a few minutes and retry, or set "
            "LLM_FALLBACK_MODEL (another model from the same provider) in .env."
        ) from last
