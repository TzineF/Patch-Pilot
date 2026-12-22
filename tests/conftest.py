import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# LLM settings from the developer's own .env must not leak into tests.
LLM_ENV = (
    "LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LLM_FALLBACK_MODEL", "LLM_BASE_URL", "LLM_THINKING_LEVEL",
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "GEMINI_MODEL", "GEMINI_FALLBACK_MODEL", "GEMINI_THINKING_LEVEL",
    "ANTHROPIC_API_KEY", "OPENAI_API_KEY",
)


@pytest.fixture(autouse=True)
def clean_llm_env(monkeypatch):
    for name in LLM_ENV:
        monkeypatch.delenv(name, raising=False)
