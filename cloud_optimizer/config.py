"""Application settings, loaded from environment variables and an optional ``.env`` file."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from .exceptions import ConfigurationError

PROJECT_ROOT = Path(__file__).resolve().parent.parent

HUGGINGFACE = "huggingface"
OPENAI = "openai"
LLM_PROVIDERS = (HUGGINGFACE, OPENAI)

DEFAULT_MODEL = "meta-llama/Meta-Llama-3-8B-Instruct"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_PROVIDER = "auto"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "data"


def _read_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer, got {raw!r}.") from exc
    if value < minimum:
        raise ConfigurationError(f"{name} must be >= {minimum}, got {value}.")
    return value


def _read_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number, got {raw!r}.") from exc
    if value < minimum:
        raise ConfigurationError(f"{name} must be >= {minimum}, got {value}.")
    return value


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for the optimizer.

    Attributes:
        hf_token: Hugging Face access token (``HF_TOKEN``). Only needed for the Hugging Face backend.
        model: Model id used for every LLM call (``HF_MODEL`` or ``OPENAI_MODEL``,
            depending on ``llm_provider``).
        provider: Hugging Face inference provider (``HF_PROVIDER``), ``auto`` by default.
        llm_provider: LLM backend (``LLM_PROVIDER``): ``huggingface`` (default) or ``openai``.
        openai_api_key: OpenAI API key (``OPENAI_API_KEY``). Only needed for the OpenAI backend.
        openai_base_url: Optional OpenAI-compatible endpoint (``OPENAI_BASE_URL``).
        temperature: Sampling temperature. Low values give more consistent JSON.
        max_tokens: Maximum tokens the model may generate per call.
        max_retries: Extra attempts, with stricter instructions, after an invalid response.
        timeout_seconds: HTTP timeout for one LLM request.
        output_dir: Folder where pipeline artifacts are read and written.
    """

    hf_token: str | None
    model: str = DEFAULT_MODEL
    provider: str = DEFAULT_PROVIDER
    temperature: float = 0.2
    max_tokens: int = 4096
    max_retries: int = 2
    timeout_seconds: float = 120.0
    output_dir: Path = DEFAULT_OUTPUT_DIR
    llm_provider: str = HUGGINGFACE
    openai_api_key: str | None = None
    openai_base_url: str | None = None

    @classmethod
    def from_env(cls, output_dir: str | Path | None = None) -> Settings:
        """Build settings from the environment, loading ``.env`` from the project root first."""
        load_dotenv(PROJECT_ROOT / ".env")
        resolved_output = Path(output_dir or os.getenv("OUTPUT_DIR") or DEFAULT_OUTPUT_DIR)

        hf_token = (os.getenv("HF_TOKEN") or "").strip() or None
        openai_api_key = (os.getenv("OPENAI_API_KEY") or "").strip() or None

        # Explicit LLM_PROVIDER wins; otherwise use OpenAI when it is the only key configured.
        default_provider = OPENAI if openai_api_key and not hf_token else HUGGINGFACE
        llm_provider = (os.getenv("LLM_PROVIDER") or default_provider).strip().lower()
        if llm_provider not in LLM_PROVIDERS:
            raise ConfigurationError(
                f"LLM_PROVIDER must be one of {', '.join(LLM_PROVIDERS)}, got {llm_provider!r}."
            )
        if llm_provider == OPENAI:
            model = os.getenv("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL
        else:
            model = os.getenv("HF_MODEL") or DEFAULT_MODEL

        return cls(
            llm_provider=llm_provider,
            hf_token=hf_token,
            openai_api_key=openai_api_key,
            openai_base_url=(os.getenv("OPENAI_BASE_URL") or "").strip() or None,
            model=model.strip(),
            provider=(os.getenv("HF_PROVIDER") or DEFAULT_PROVIDER).strip(),
            temperature=_read_float("LLM_TEMPERATURE", 0.2),
            max_tokens=_read_int("LLM_MAX_TOKENS", 4096, minimum=256),
            max_retries=_read_int("LLM_MAX_RETRIES", 2),
            timeout_seconds=_read_float("LLM_TIMEOUT_SECONDS", 120.0, minimum=1.0),
            output_dir=resolved_output.expanduser().resolve(),
        )
