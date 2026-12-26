"""Reliable JSON generation from an LLM.

Small instruction-tuned models occasionally wrap JSON in prose or markdown,
truncate it, or ignore part of the requested structure. :func:`generate_json`
handles that in one place:

1. Ask the model for JSON.
2. Extract the JSON value from the reply (tolerating code fences / preambles).
3. Normalise harmless variations (casing, numeric strings, ...) if a normaliser is given.
4. Validate against a JSON Schema, then against task-specific business rules.
5. On failure, retry with stricter instructions that list the exact errors.
6. After the final attempt, raise :class:`LLMResponseError` - never return bad data.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Sequence
from typing import Any

from jsonschema import Draft202012Validator

from .exceptions import LLMResponseError
from .llm_client import LLMClient, Message

logger = logging.getLogger(__name__)

Validator = Callable[[Any], list[str]]
Normalizer = Callable[[Any], Any]

_CODE_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.DOTALL)
_MAX_REPORTED_ERRORS = 10
_MAX_ECHOED_RESPONSE_CHARS = 6000

STRICT_JSON_RULES = (
    "Output rules (mandatory):\n"
    "- Respond with a single valid JSON value and nothing else.\n"
    "- Do not use markdown, code fences, comments or explanations.\n"
    "- Use double quotes for all keys and strings; no trailing commas.\n"
    "- Numbers must be plain numbers (no currency symbols, units or thousands separators)."
)


def extract_json(text: str) -> Any:
    """Parse the first JSON object or array found in ``text``.

    Raises:
        ValueError: If no valid JSON value can be found.
    """
    candidates = [match.strip() for match in _CODE_FENCE.findall(text)]
    candidates.append(text.strip())

    decoder = json.JSONDecoder()
    last_error: Exception | None = None
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc
        # Fall back to decoding from the first '{' or '[' (handles prose before/after).
        starts = [i for i in (candidate.find("{"), candidate.find("[")) if i != -1]
        for start in sorted(starts):
            try:
                value, _ = decoder.raw_decode(candidate, start)
                return value
            except json.JSONDecodeError as exc:
                last_error = exc
    raise ValueError(f"no parseable JSON found ({last_error})")


def schema_errors(data: Any, schema: dict[str, Any]) -> list[str]:
    """Return human-readable JSON Schema violations for ``data`` (empty if valid)."""
    validator = Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path))
    messages = []
    for error in errors[:_MAX_REPORTED_ERRORS]:
        location = "/".join(str(part) for part in error.absolute_path) or "<root>"
        messages.append(f"{location}: {error.message}")
    if len(errors) > _MAX_REPORTED_ERRORS:
        messages.append(f"... and {len(errors) - _MAX_REPORTED_ERRORS} more schema errors")
    return messages


def build_retry_prompt(errors: Sequence[str]) -> str:
    """Stricter follow-up instruction listing exactly what was wrong last time."""
    listed = "\n".join(f"- {error}" for error in errors)
    return (
        "Your previous response was rejected because of these problems:\n"
        f"{listed}\n\n"
        "Fix every problem and send the complete corrected JSON again.\n"
        f"{STRICT_JSON_RULES}"
    )


def generate_json(
    client: LLMClient,
    *,
    task: str,
    system_prompt: str,
    user_prompt: str,
    schema: dict[str, Any],
    validators: Sequence[Validator] = (),
    normalizer: Normalizer | None = None,
    max_retries: int = 2,
) -> Any:
    """Ask ``client`` for JSON and return it only once it passes every check.

    Args:
        client: LLM backend.
        task: Short name used in logs and error messages.
        system_prompt: System message describing the model's role.
        user_prompt: The task instructions.
        schema: JSON Schema the response must satisfy.
        validators: Extra business-rule checks, run only after the schema passes.
            Each returns a list of error strings (empty when valid).
        normalizer: Optional function that cleans harmless variations before validation.
        max_retries: Number of additional attempts after the first one.

    Raises:
        LLMResponseError: If no valid response is produced within the attempts allowed.
        LLMError: If the provider itself fails.
    """
    base_messages: list[Message] = [
        {"role": "system", "content": f"{system_prompt}\n\n{STRICT_JSON_RULES}"},
        {"role": "user", "content": user_prompt},
    ]
    messages = base_messages
    attempts = max_retries + 1
    errors: list[str] = []
    raw = ""

    for attempt in range(1, attempts + 1):
        logger.info("Requesting %s from LLM (attempt %d/%d)", task, attempt, attempts)
        raw = client.complete(messages)
        logger.debug("Raw LLM response for %s (attempt %d):\n%s", task, attempt, raw)

        try:
            data = extract_json(raw)
        except ValueError as exc:
            errors = [f"Response is not valid JSON: {exc}"]
        else:
            if normalizer is not None:
                data = normalizer(data)
            errors = schema_errors(data, schema)
            if not errors:
                errors = [error for check in validators for error in check(data)]
            if not errors:
                logger.info("Received valid %s on attempt %d", task, attempt)
                return data

        if attempt < attempts:
            logger.warning(
                "Invalid %s from LLM (attempt %d/%d): %s - retrying with stricter instructions",
                task, attempt, attempts, "; ".join(errors[:3]),
            )
            # Keep the context small: original request + last answer + correction.
            messages = [
                *base_messages,
                {"role": "assistant", "content": raw[:_MAX_ECHOED_RESPONSE_CHARS]},
                {"role": "user", "content": build_retry_prompt(errors)},
            ]

    raise LLMResponseError(task=task, errors=errors, raw_response=raw, attempts=attempts)
