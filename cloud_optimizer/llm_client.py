"""Thin abstraction over the chat-completion LLM backend.

The rest of the application depends only on the :class:`LLMClient` protocol, so
backends can be swapped (or faked in tests) without touching business logic.
Two backends are provided:

* :class:`HuggingFaceClient` - Hugging Face Inference API (default).
* :class:`OpenAIClient` - OpenAI API, or any OpenAI-compatible endpoint.

:func:`create_llm_client` picks one based on ``LLM_PROVIDER``.
"""

from __future__ import annotations

from typing import Any, Protocol

from .config import OPENAI, Settings
from .exceptions import ConfigurationError, LLMError

Message = dict[str, str]


class LLMClient(Protocol):
    """Anything that can turn a list of chat messages into a text completion."""

    model: str

    def complete(self, messages: list[Message]) -> str:
        """Return the assistant's reply for ``messages``."""
        ...


def create_llm_client(settings: Settings) -> LLMClient:
    """Build the client for the backend selected by ``settings.llm_provider``."""
    if settings.llm_provider == OPENAI:
        return OpenAIClient(settings)
    return HuggingFaceClient(settings)


def _require_content(content: str | None, model: str) -> str:
    if not content or not content.strip():
        raise LLMError(f"Model '{model}' returned an empty response.")
    return content


class HuggingFaceClient:
    """Chat-completion client backed by the Hugging Face Inference API."""

    def __init__(self, settings: Settings) -> None:
        if not settings.hf_token:
            raise ConfigurationError(
                "HF_TOKEN is not set. Create a token at https://huggingface.co/settings/tokens "
                "(with 'Make calls to Inference Providers' permission) and add it to your .env "
                "file, or set LLM_PROVIDER=openai to use an OpenAI API key instead."
            )
        # Imported lazily so commands that need no LLM (view/export) start fast.
        from huggingface_hub import InferenceClient

        self.model = settings.model
        self._settings = settings
        self._client = InferenceClient(
            model=settings.model,
            token=settings.hf_token,
            provider=settings.provider,  # type: ignore[arg-type]
            timeout=settings.timeout_seconds,
        )

    def complete(self, messages: list[Message]) -> str:
        try:
            response = self._client.chat_completion(
                messages=messages,
                max_tokens=self._settings.max_tokens,
                temperature=self._settings.temperature,
            )
        except Exception as exc:  # The SDK raises many transport/HTTP error types.
            raise LLMError(f"Request to Hugging Face model '{self.model}' failed: {exc}") from exc

        content = response.choices[0].message.content if response.choices else None
        return _require_content(content, self.model)


class OpenAIClient:
    """Chat-completion client backed by the OpenAI API (or a compatible endpoint).

    Requests use JSON mode (``response_format={"type": "json_object"}``), so the API
    itself guarantees a syntactically valid JSON object. Schema and business-rule
    validation still run on top of it.
    """

    def __init__(self, settings: Settings, sdk_client: Any = None) -> None:
        if sdk_client is None:
            if not settings.openai_api_key:
                raise ConfigurationError(
                    "OPENAI_API_KEY is not set. Add your key to the .env file "
                    "(https://platform.openai.com/api-keys)."
                )
            from openai import OpenAI  # Lazy import, as for Hugging Face.

            sdk_client = OpenAI(
                api_key=settings.openai_api_key,
                base_url=settings.openai_base_url,
                timeout=settings.timeout_seconds,
                max_retries=2,  # SDK-level retries for rate limits / transient errors.
            )
        self.model = settings.model
        self._settings = settings
        self._client = sdk_client
        # Some models (e.g. reasoning models) only accept the default temperature.
        self._send_temperature = True

    def _request(self, messages: list[Message]) -> Any:
        params: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_completion_tokens": self._settings.max_tokens,
            "response_format": {"type": "json_object"},
        }
        if self._send_temperature:
            params["temperature"] = self._settings.temperature
        return self._client.chat.completions.create(**params)

    def complete(self, messages: list[Message]) -> str:
        try:
            try:
                response = self._request(messages)
            except Exception as exc:
                if not (self._send_temperature and "temperature" in str(exc).lower()):
                    raise
                # The model rejected a custom temperature: retry once with the default.
                self._send_temperature = False
                response = self._request(messages)
        except Exception as exc:  # openai.APIError subclasses, network errors, ...
            raise LLMError(f"Request to OpenAI model '{self.model}' failed: {exc}") from exc

        choice = response.choices[0] if response.choices else None
        if choice is not None and choice.finish_reason == "length":
            raise LLMError(
                f"OpenAI model '{self.model}' hit the token limit before finishing. "
                "Increase LLM_MAX_TOKENS in .env."
            )
        return _require_content(choice.message.content if choice else None, self.model)
