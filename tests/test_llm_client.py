"""Backend selection and the OpenAI client, tested with a fake SDK (no network)."""

from types import SimpleNamespace

import pytest

from cloud_optimizer.config import DEFAULT_MODEL, DEFAULT_OPENAI_MODEL, Settings
from cloud_optimizer.exceptions import ConfigurationError, LLMError
from cloud_optimizer.llm_client import HuggingFaceClient, OpenAIClient, create_llm_client

ENV_VARS = ("LLM_PROVIDER", "HF_TOKEN", "HF_MODEL", "OPENAI_API_KEY", "OPENAI_MODEL", "OPENAI_BASE_URL")


@pytest.fixture
def clean_env(monkeypatch):
    """Isolate tests from the developer's real .env file and environment."""
    monkeypatch.setattr("cloud_optimizer.config.load_dotenv", lambda *args, **kwargs: None)
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


# ------------------------------------------------------------ configuration

def test_defaults_to_huggingface(clean_env):
    settings = Settings.from_env()
    assert settings.llm_provider == "huggingface"
    assert settings.model == DEFAULT_MODEL


def test_openai_selected_automatically_when_only_openai_key_is_set(clean_env):
    clean_env.setenv("OPENAI_API_KEY", "sk-test")
    settings = Settings.from_env()
    assert settings.llm_provider == "openai"
    assert settings.model == DEFAULT_OPENAI_MODEL


def test_explicit_provider_and_model_win(clean_env):
    clean_env.setenv("OPENAI_API_KEY", "sk-test")
    clean_env.setenv("HF_TOKEN", "hf-test")
    clean_env.setenv("LLM_PROVIDER", "OpenAI")
    clean_env.setenv("OPENAI_MODEL", "gpt-4.1")
    settings = Settings.from_env()
    assert (settings.llm_provider, settings.model) == ("openai", "gpt-4.1")


def test_unknown_provider_is_rejected(clean_env):
    clean_env.setenv("LLM_PROVIDER", "gemini")
    with pytest.raises(ConfigurationError, match="LLM_PROVIDER"):
        Settings.from_env()


def test_factory_reports_missing_keys():
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_llm_client(Settings(hf_token=None, llm_provider="openai"))
    with pytest.raises(ConfigurationError, match="HF_TOKEN"):
        create_llm_client(Settings(hf_token=None))


def test_factory_builds_selected_backend():
    openai_settings = Settings(hf_token=None, llm_provider="openai", openai_api_key="sk-test")
    assert isinstance(create_llm_client(openai_settings), OpenAIClient)
    assert isinstance(create_llm_client(Settings(hf_token="hf-test")), HuggingFaceClient)


# ------------------------------------------------------------ OpenAI client

class FakeCompletions:
    """Mimics ``client.chat.completions`` and records each request."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def create(self, **params):
        self.requests.append(params)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        content, finish_reason = outcome
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason=finish_reason)])


def make_client(*outcomes):
    completions = FakeCompletions(outcomes)
    sdk = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    settings = Settings(hf_token=None, llm_provider="openai", model="gpt-4.1", max_tokens=1000)
    return OpenAIClient(settings, sdk_client=sdk), completions


def test_openai_client_requests_json_mode():
    client, completions = make_client(('{"ok": true}', "stop"))
    assert client.complete([{"role": "user", "content": "JSON please"}]) == '{"ok": true}'
    request = completions.requests[0]
    assert request["response_format"] == {"type": "json_object"}
    assert request["model"] == "gpt-4.1"
    assert request["max_completion_tokens"] == 1000
    assert "temperature" in request


def test_openai_client_drops_temperature_when_model_rejects_it():
    client, completions = make_client(
        ValueError("Unsupported value: 'temperature' does not support 0.2"),
        ('{"ok": true}', "stop"),
        ('{"ok": true}', "stop"),
    )
    client.complete([{"role": "user", "content": "x"}])
    client.complete([{"role": "user", "content": "x"}])
    assert "temperature" in completions.requests[0]
    assert "temperature" not in completions.requests[1]
    assert "temperature" not in completions.requests[2]  # Remembered for later calls.


def test_openai_client_wraps_api_errors():
    client, _ = make_client(RuntimeError("rate limited"))
    with pytest.raises(LLMError, match="rate limited"):
        client.complete([{"role": "user", "content": "x"}])


def test_openai_client_reports_truncated_output():
    client, _ = make_client(('{"partial": ', "length"))
    with pytest.raises(LLMError, match="LLM_MAX_TOKENS"):
        client.complete([{"role": "user", "content": "x"}])


def test_openai_client_rejects_empty_reply():
    client, _ = make_client(("  ", "stop"))
    with pytest.raises(LLMError, match="empty"):
        client.complete([{"role": "user", "content": "x"}])
