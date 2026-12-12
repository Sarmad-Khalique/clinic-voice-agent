"""Choosing the LLM provider from settings: no network calls, the plugins only build clients."""

import pytest
from livekit.plugins import google, openai

from clinic_agent.config import AgentSettings
from clinic_agent.main import build_llm


def settings(**overrides) -> AgentSettings:
    # _env_file=None: ignore the developer's real .env so the test sees only these values.
    return AgentSettings(_env_file=None, **overrides)


def test_google_is_the_default_provider():
    llm = build_llm(settings(google_api_key="test-key"))

    assert isinstance(llm, google.LLM)
    assert llm.model == "gemini-3.5-flash-lite"


def test_openai_provider_uses_its_own_default_model():
    llm = build_llm(settings(llm_provider="openai", openai_api_key="test-key"))

    assert isinstance(llm, openai.responses.LLM)
    assert llm.model == "gpt-6-luna"


def test_llm_model_overrides_the_provider_default():
    llm = build_llm(settings(llm_provider="openai", llm_model="gpt-5.5", openai_api_key="test-key"))

    assert llm.model == "gpt-5.5"


# The plugin keeps request options in _opts; reading it is the only way to see what will be sent.
def test_openai_reasons_a_little_by_default():
    # "none" made Luna call end_call on "I'd like to book" (see docs/design.md).
    llm = build_llm(settings(llm_provider="openai", openai_api_key="test-key"))

    assert llm._opts.reasoning == {"effort": "low"}


def test_openai_reasoning_effort_is_configurable():
    llm = build_llm(
        settings(llm_provider="openai", openai_reasoning_effort="medium", openai_api_key="test-key")
    )

    assert llm._opts.reasoning == {"effort": "medium"}


def test_missing_key_for_the_chosen_provider_is_a_clear_error():
    # A Google key alone isn't enough once OpenAI is chosen.
    with pytest.raises(RuntimeError, match="OPENAI_API_KEY is not set"):
        build_llm(settings(llm_provider="openai", google_api_key="test-key"))


def test_unknown_provider_is_rejected_when_settings_load():
    with pytest.raises(ValueError, match="llm_provider"):
        settings(llm_provider="anthropic")
