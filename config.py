"""Runtime settings for Patch Pilot, read from the environment (.env).

Every setting can also be overridden from the CLI. Keeping them in one
dataclass means the graph never reads os.environ directly, which keeps the
nodes easy to test.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent
load_dotenv(PROJECT_ROOT / ".env")

RISK_LEVELS = ("low", "medium", "high")

# --- LLM providers ---------------------------------------------------------------
# "openai-compatible" covers any service with an OpenAI-style API at its own URL
# (OpenRouter, Groq, DeepSeek, Together, a local Ollama, ...): set LLM_BASE_URL.
PROVIDERS = ("gemini", "anthropic", "openai", "openai-compatible")
PROVIDER_LABELS = {
    "gemini": "Google Gemini",
    "anthropic": "Anthropic Claude",
    "openai": "OpenAI",
    "openai-compatible": "OpenAI-compatible",
}
# Used when no model is given. OpenAI and OpenAI-compatible have no default:
# model names differ per account and service, so the user names one.
DEFAULT_MODELS = {"gemini": "gemini-3.5-flash", "anthropic": "claude-opus-5-5"}
# Provider-specific key variables, checked after LLM_API_KEY.
PROVIDER_KEY_ENVS = {
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "openai": ("OPENAI_API_KEY",),
    "openai-compatible": (),
}


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env(*names: str, default: str = "") -> str:
    """First non-empty value among the given environment variables."""
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return default


def _env_provider() -> str:
    return _env("LLM_PROVIDER", default="gemini").lower()


@dataclass
class Settings:
    # LLM. Leave model / api_key / fallback_model empty to take them from the
    # environment for the chosen provider (see the llm_* properties below).
    provider: str = field(default_factory=_env_provider)
    model: str = ""
    api_key: str = field(default="", repr=False)  # never printed or sent back to the browser
    base_url: str = field(default_factory=lambda: _env("LLM_BASE_URL"))
    # Gemini 3.x reasoning depth: minimal | low | medium | high (blank = model default).
    # Only Gemini uses it; other providers ignore it.
    thinking_level: str = field(
        default_factory=lambda: _env("LLM_THINKING_LEVEL", "GEMINI_THINKING_LEVEL").lower()
    )
    # Optional second model to try when the main one stays overloaded.
    fallback_model: str = ""
    # Retries on overload / rate-limit errors, with backoff 5s, 10s, 20s, 40s, then 60s max.
    llm_retries: int = field(default_factory=lambda: int(_env("LLM_RETRIES", "GEMINI_RETRIES", default="6")))
    llm_retry_max_wait: float = field(
        default_factory=lambda: float(_env("LLM_RETRY_MAX_WAIT", "GEMINI_RETRY_MAX_WAIT", default="60"))
    )
    max_iterations: int = field(default_factory=lambda: int(os.getenv("MAX_ITERATIONS", "4")))

    # Reviewer agent
    # When true, every diff goes to the human no matter what the reviewer says.
    force_human_review: bool = field(default_factory=lambda: _bool("FORCE_HUMAN_REVIEW", False))
    # Highest risk level that may be auto-approved: "none", "low" or "medium".
    auto_approve_max_risk: str = field(
        default_factory=lambda: os.getenv("AUTO_APPROVE_MAX_RISK", "low").strip().lower()
    )
    # Ask the LLM for a second opinion on top of the rule-based score.
    # The LLM can only raise a diff's risk, never lower it.
    reviewer_use_llm: bool = field(default_factory=lambda: _bool("REVIEWER_USE_LLM", True))

    # Sandbox: "e2b" (default, isolated VM) or "local" (subprocess on your
    # machine; only for the bundled sample or repos you trust).
    sandbox: str = field(default_factory=lambda: os.getenv("SANDBOX", "e2b").strip().lower())

    # GitHub
    github_token: str = field(default_factory=lambda: os.getenv("GITHUB_TOKEN", ""))
    open_pr: bool = field(default_factory=lambda: _bool("OPEN_PR", True))
    pr_draft: bool = field(default_factory=lambda: _bool("PR_DRAFT", True))
    # Pause for a final yes/no before pushing and opening the PR.
    confirm_before_pr: bool = field(default_factory=lambda: _bool("CONFIRM_BEFORE_PR", True))

    runs_dir: Path = field(
        default_factory=lambda: Path(os.getenv("RUNS_DIR", str(PROJECT_ROOT / "runs"))).resolve()
    )

    # --- resolved LLM values ---------------------------------------------------
    # LLM_API_KEY / LLM_MODEL / LLM_FALLBACK_MODEL belong to LLM_PROVIDER, so they
    # only apply when this run uses that provider. A run that picks another
    # provider (from the CLI or the web form) falls back to that provider's own
    # variables, never to another provider's key.
    def _uses_env_provider(self) -> bool:
        return self.provider == _env_provider()

    @property
    def llm_api_key(self) -> str:
        if self.api_key.strip():
            return self.api_key.strip()
        generic = ("LLM_API_KEY",) if self._uses_env_provider() else ()
        return _env(*generic, *PROVIDER_KEY_ENVS.get(self.provider, ()))

    @property
    def llm_model(self) -> str:
        if self.model.strip():
            return self.model.strip()
        names = (("LLM_MODEL",) if self._uses_env_provider() else ()) + (
            ("GEMINI_MODEL",) if self.provider == "gemini" else ()
        )
        return _env(*names, default=DEFAULT_MODELS.get(self.provider, ""))

    @property
    def llm_fallback_model(self) -> str:
        if self.fallback_model.strip():
            return self.fallback_model.strip()
        names = (("LLM_FALLBACK_MODEL",) if self._uses_env_provider() else ()) + (
            ("GEMINI_FALLBACK_MODEL",) if self.provider == "gemini" else ()
        )
        return _env(*names)

    def llm_key_hint(self) -> str:
        """Where the key for this provider can come from, for error messages."""
        names = ["LLM_API_KEY", *PROVIDER_KEY_ENVS.get(self.provider, ())]
        return " or ".join(names)

    def llm_problems(self) -> list[str]:
        """What is missing before this provider can be called. Empty means ready."""
        problems = []
        if not self.llm_api_key:
            problems.append(f"No API key for {PROVIDER_LABELS[self.provider]} (set {self.llm_key_hint()}).")
        if not self.llm_model:
            problems.append(f"No model for {PROVIDER_LABELS[self.provider]} (set LLM_MODEL or pass --model).")
        if self.provider == "openai-compatible" and not self.base_url.strip():
            problems.append("OpenAI-compatible needs the service URL (set LLM_BASE_URL or pass --base-url).")
        return problems

    def __post_init__(self) -> None:
        self.provider = self.provider.strip().lower()
        if self.provider not in PROVIDERS:
            raise ValueError(f"LLM_PROVIDER must be one of: {', '.join(PROVIDERS)} (got {self.provider!r})")
        if self.auto_approve_max_risk not in ("none", *RISK_LEVELS[:2]):
            raise ValueError(
                "AUTO_APPROVE_MAX_RISK must be one of: none, low, medium "
                f"(got {self.auto_approve_max_risk!r})"
            )
        if self.thinking_level not in ("", "minimal", "low", "medium", "high"):
            raise ValueError(
                "LLM_THINKING_LEVEL must be minimal, low, medium or high "
                f"(got {self.thinking_level!r})"
            )
        if self.sandbox not in ("e2b", "local"):
            raise ValueError(f"SANDBOX must be 'e2b' or 'local' (got {self.sandbox!r})")
