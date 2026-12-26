"""JSON Schemas for every LLM-generated artifact.

Schemas describe *structure*; business rules that span several fields (budget
range, category coverage, multi-cloud coverage) live next to the step that
needs them.
"""

from __future__ import annotations

from typing import Any

BILLING_CATEGORIES = ("compute", "database", "storage", "networking", "monitoring", "other")
REQUIRED_BILLING_CATEGORIES = ("compute", "database", "storage", "networking", "monitoring")

RECOMMENDATION_TYPES = (
    "open_source",
    "free_tier",
    "alternative_provider",
    "right_sizing",
    "reserved_instances",
    "spot_instances",
    "serverless",
    "autoscaling",
    "cost_effective_storage",
    "caching",
    "architecture",
    "optimization",
)
LEVELS = ("low", "medium", "high")

MIN_BILLING_RECORDS = 12
MAX_BILLING_RECORDS = 20
MIN_RECOMMENDATIONS = 6
MAX_RECOMMENDATIONS = 10

_NON_EMPTY_STRING: dict[str, Any] = {"type": "string", "minLength": 1}
_NON_NEGATIVE_NUMBER: dict[str, Any] = {"type": "number", "minimum": 0}

PROJECT_PROFILE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Project profile",
    "type": "object",
    "required": [
        "name",
        "budget_inr_per_month",
        "description",
        "tech_stack",
        "non_functional_requirements",
    ],
    "properties": {
        "name": _NON_EMPTY_STRING,
        "budget_inr_per_month": _NON_NEGATIVE_NUMBER,
        "description": _NON_EMPTY_STRING,
        "tech_stack": {
            "type": "object",
            "minProperties": 1,
            "additionalProperties": _NON_EMPTY_STRING,
        },
        "non_functional_requirements": {"type": "array", "items": _NON_EMPTY_STRING},
        "expected_monthly_users": {"type": ["integer", "null"], "minimum": 0},
    },
    "additionalProperties": False,
}

BILLING_RECORD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "month",
        "service",
        "resource_id",
        "region",
        "usage_type",
        "usage_quantity",
        "unit",
        "cost_inr",
        "desc",
        "category",
    ],
    "properties": {
        "month": {"type": "string", "pattern": r"^\d{4}-(0[1-9]|1[0-2])$"},
        "service": _NON_EMPTY_STRING,
        "resource_id": _NON_EMPTY_STRING,
        "region": _NON_EMPTY_STRING,
        "usage_type": _NON_EMPTY_STRING,
        "usage_quantity": _NON_NEGATIVE_NUMBER,
        "unit": _NON_EMPTY_STRING,
        "cost_inr": _NON_NEGATIVE_NUMBER,
        "desc": _NON_EMPTY_STRING,
        "category": {"enum": list(BILLING_CATEGORIES)},
    },
    "additionalProperties": False,
}

MOCK_BILLING_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Mock billing records",
    "type": "array",
    "minItems": MIN_BILLING_RECORDS,
    "maxItems": MAX_BILLING_RECORDS,
    "items": BILLING_RECORD_SCHEMA,
}

RECOMMENDATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "title",
        "service",
        "current_cost",
        "potential_savings",
        "recommendation_type",
        "description",
        "implementation_effort",
        "risk_level",
        "steps",
        "cloud_providers",
    ],
    "properties": {
        "title": _NON_EMPTY_STRING,
        "service": _NON_EMPTY_STRING,
        "current_cost": _NON_NEGATIVE_NUMBER,
        "potential_savings": _NON_NEGATIVE_NUMBER,
        "recommendation_type": {"enum": list(RECOMMENDATION_TYPES)},
        "description": _NON_EMPTY_STRING,
        "implementation_effort": {"enum": list(LEVELS)},
        "risk_level": {"enum": list(LEVELS)},
        "steps": {"type": "array", "minItems": 2, "items": _NON_EMPTY_STRING},
        "cloud_providers": {"type": "array", "minItems": 1, "items": _NON_EMPTY_STRING},
    },
    "additionalProperties": False,
}

RECOMMENDATIONS_RESPONSE_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Cost optimization recommendations",
    "type": "object",
    "required": ["recommendations"],
    "properties": {
        "recommendations": {
            "type": "array",
            "minItems": MIN_RECOMMENDATIONS,
            "maxItems": MAX_RECOMMENDATIONS,
            "items": RECOMMENDATION_SCHEMA,
        }
    },
    "additionalProperties": False,
}
