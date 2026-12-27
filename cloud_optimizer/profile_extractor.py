"""Step 1 - extract a structured project profile from a free-text description.

The profile is produced exclusively by the LLM; this module only prompts,
validates and tidies the formatting of what the model returns.
"""

from __future__ import annotations

from typing import Any

from .exceptions import CostOptimizerError
from .llm_client import LLMClient
from .prompts import PROFILE_SYSTEM_PROMPT, build_profile_prompt
from .schemas import PROJECT_PROFILE_SCHEMA
from .structured_output import generate_json
from .values import coerce_number, pick_keys

_PROFILE_KEYS = tuple(PROJECT_PROFILE_SCHEMA["properties"])


def normalize_profile(data: Any) -> Any:
    """Fix harmless formatting variations; leave real errors for the schema to report."""
    if not isinstance(data, dict):
        return data
    profile = pick_keys(data, _PROFILE_KEYS)

    profile["budget_inr_per_month"] = coerce_number(profile.get("budget_inr_per_month"))
    if "expected_monthly_users" in profile:
        users = coerce_number(profile["expected_monthly_users"])
        profile["expected_monthly_users"] = int(users) if isinstance(users, float) else users

    tech_stack = profile.get("tech_stack")
    if isinstance(tech_stack, dict):
        cleaned: dict[str, Any] = {}
        for role, tech in tech_stack.items():
            if isinstance(tech, list):
                tech = ", ".join(str(item) for item in tech)
            if tech is None or (isinstance(tech, str) and not tech.strip()):
                continue  # Drop roles the model left empty.
            cleaned[str(role).strip().lower()] = str(tech).strip().lower()
        profile["tech_stack"] = cleaned

    nfrs = profile.get("non_functional_requirements")
    if isinstance(nfrs, str):
        nfrs = [part.strip() for part in nfrs.split(",")]
    if isinstance(nfrs, list):
        profile["non_functional_requirements"] = [
            str(item).strip().lower() for item in nfrs if str(item).strip()
        ]
    return profile


def extract_profile(client: LLMClient, description: str, *, max_retries: int = 2) -> dict[str, Any]:
    """Return a validated project profile for ``description``.

    Raises:
        CostOptimizerError: If the description is empty.
        LLMResponseError: If the model never returns a valid profile.
    """
    if not description or not description.strip():
        raise CostOptimizerError("The project description is empty.")

    return generate_json(
        client,
        task="project profile",
        system_prompt=PROFILE_SYSTEM_PROMPT,
        user_prompt=build_profile_prompt(description),
        schema=PROJECT_PROFILE_SCHEMA,
        normalizer=normalize_profile,
        max_retries=max_retries,
    )
