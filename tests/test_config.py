"""Provider selection: which key, model and URL each provider ends up with."""
import pytest

from config import Settings


def test_defaults_to_gemini_with_legacy_variables(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "g-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-x")
    s = Settings()
    assert s.provider == "gemini" and s.llm_api_key == "g-key" and s.llm_model == "gemini-x"
    assert s.llm_problems() == []


def test_generic_variables_apply_to_their_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_API_KEY", "generic-key")
    s = Settings()
    assert s.provider == "anthropic" and s.llm_api_key == "generic-key" and s.llm_model == "claude-opus-5-5"


def test_generic_key_is_not_reused_for_another_provider(monkeypatch):
    """LLM_API_KEY belongs to LLM_PROVIDER: picking OpenAI must not send it the Gemini key."""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "gemini-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-x")
    s = Settings(provider="openai")
    assert s.llm_api_key == "" and s.llm_model == ""
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    assert s.llm_api_key == "openai-key"


def test_typed_key_and_model_win():
    s = Settings(provider="anthropic", api_key=" typed ", model="claude-sonnet-5-5")
    assert s.llm_api_key == "typed" and s.llm_model == "claude-sonnet-5-5"


def test_problems_name_what_is_missing():
    problems = Settings(provider="openai-compatible").llm_problems()
    assert len(problems) == 3
    assert any("API key" in p for p in problems) and any("model" in p for p in problems)
    assert any("LLM_BASE_URL" in p for p in problems)


def test_unknown_provider_rejected():
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        Settings(provider="mystery")


def test_api_key_hidden_from_repr():
    assert "secret-value" not in repr(Settings(provider="anthropic", api_key="secret-value"))
