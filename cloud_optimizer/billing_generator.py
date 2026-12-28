"""Step 2 - generate realistic, budget-aware synthetic billing with the LLM.

The generator is cloud-agnostic: it detects the hosting provider from the
project profile (AWS, Azure or GCP) and tells the model to use that provider's
real service names and an Indian region. Projects without a stated provider
default to AWS.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from .llm_client import LLMClient
from .prompts import BILLING_SYSTEM_PROMPT, build_billing_prompt
from .schemas import BILLING_RECORD_SCHEMA, MOCK_BILLING_SCHEMA, REQUIRED_BILLING_CATEGORIES
from .structured_output import Validator, generate_json
from .values import coerce_number, pick_keys

# The prompt asks for 70-130% of budget; validation accepts a wider band so a
# slightly-off model answer is not rejected for no practical benefit.
PROMPT_BUDGET_RANGE = (0.7, 1.3)
ACCEPTED_BUDGET_RANGE = (0.5, 1.6)

_RECORD_KEYS = tuple(BILLING_RECORD_SCHEMA["properties"])
_CATEGORY_ALIASES = {
    "db": "database",
    "databases": "database",
    "network": "networking",
    "cdn": "networking",
    "observability": "monitoring",
    "logging": "monitoring",
    "storages": "storage",
}


@dataclass(frozen=True)
class CloudProvider:
    """Naming hints that make generated billing look like a specific cloud's invoice."""

    key: str
    display_name: str
    region: str
    service_examples: str
    keywords: tuple[str, ...]


PROVIDERS: dict[str, CloudProvider] = {
    "aws": CloudProvider(
        key="aws",
        display_name="AWS",
        region="ap-south-1",
        service_examples=(
            "EC2, RDS, DocumentDB, S3, EBS, CloudFront, Elastic Load Balancing, Route 53, "
            "Data Transfer, CloudWatch, Lambda, ElastiCache"
        ),
        keywords=("aws", "amazon", "ec2", "lambda"),
    ),
    "azure": CloudProvider(
        key="azure",
        display_name="Azure",
        region="centralindia",
        service_examples=(
            "Virtual Machines, Azure Database for PostgreSQL, Cosmos DB, Blob Storage, "
            "Managed Disks, Azure Front Door, Load Balancer, Bandwidth, Azure Monitor, "
            "Azure Functions, Azure Cache for Redis"
        ),
        keywords=("azure", "microsoft"),
    ),
    "gcp": CloudProvider(
        key="gcp",
        display_name="GCP",
        region="asia-south1",
        service_examples=(
            "Compute Engine, Cloud SQL, Firestore, Cloud Storage, Persistent Disk, Cloud CDN, "
            "Cloud Load Balancing, Network Egress, Cloud Monitoring, Cloud Run, Memorystore"
        ),
        keywords=("gcp", "google cloud", "firebase", "cloud run", "gke"),
    ),
}
DEFAULT_PROVIDER = "aws"


def detect_provider(profile: dict[str, Any]) -> CloudProvider:
    """Pick the cloud provider named in the profile, defaulting to AWS."""
    stack = profile.get("tech_stack", {})
    hosting = str(stack.get("hosting", "")).lower()
    everything = " ".join([hosting, *map(str, stack.values()), str(profile.get("description", ""))])
    everything = everything.lower()

    # The explicit "hosting" entry wins; otherwise search the whole profile.
    for text in (hosting, everything):
        for provider in PROVIDERS.values():
            if any(keyword in text for keyword in provider.keywords):
                return provider
    return PROVIDERS[DEFAULT_PROVIDER]


def previous_month(today: date | None = None) -> str:
    """Billing month to simulate: the last complete calendar month, as ``YYYY-MM``."""
    first_of_month = (today or date.today()).replace(day=1)
    return (first_of_month - timedelta(days=1)).strftime("%Y-%m")


def normalize_billing(data: Any) -> Any:
    """Unwrap ``{"records": [...]}`` style answers and tidy each record."""
    if isinstance(data, dict):
        lists = [value for value in data.values() if isinstance(value, list)]
        if len(lists) == 1:
            data = lists[0]
    if not isinstance(data, list):
        return data

    records = []
    for item in data:
        if not isinstance(item, dict):
            records.append(item)
            continue
        record = pick_keys(item, _RECORD_KEYS)
        record["usage_quantity"] = coerce_number(record.get("usage_quantity"))
        record["cost_inr"] = coerce_number(record.get("cost_inr"))
        category = str(record.get("category", "")).strip().lower().replace(" ", "_")
        record["category"] = _CATEGORY_ALIASES.get(category, category)
        records.append(record)
    return records


def _check_category_coverage(records: list[dict[str, Any]]) -> list[str]:
    present = {record["category"] for record in records}
    missing = [category for category in REQUIRED_BILLING_CATEGORIES if category not in present]
    if missing:
        return [f"Records are missing these required categories: {', '.join(missing)}."]
    return []


def _check_single_month(month: str) -> Validator:
    def check(records: list[dict[str, Any]]) -> list[str]:
        wrong = sorted({r["month"] for r in records if r["month"] != month})
        return [f'Every record must use month "{month}"; found {", ".join(wrong)}.'] if wrong else []

    return check


def _check_budget(budget: float) -> Validator:
    low, high = (budget * factor for factor in ACCEPTED_BUDGET_RANGE)

    def check(records: list[dict[str, Any]]) -> list[str]:
        total = sum(record["cost_inr"] for record in records)
        if low <= total <= high:
            return []
        target_low, target_high = (budget * factor for factor in PROMPT_BUDGET_RANGE)
        return [
            f"The cost_inr values add up to {total:,.0f}, which is not realistic for a "
            f"budget of {budget:,.0f}. Scale the costs so the total is between "
            f"{target_low:,.0f} and {target_high:,.0f}."
        ]

    return check


def generate_billing(
    client: LLMClient,
    profile: dict[str, Any],
    *,
    month: str | None = None,
    max_retries: int = 2,
) -> list[dict[str, Any]]:
    """Return 12-20 validated synthetic billing records for ``profile``.

    Raises:
        LLMResponseError: If the model never returns valid billing data.
    """
    provider = detect_provider(profile)
    billing_month = month or previous_month()
    budget = float(profile.get("budget_inr_per_month") or 0)

    validators: list[Callable[[Any], list[str]]] = [
        _check_category_coverage,
        _check_single_month(billing_month),
    ]
    cost_range = None
    if budget > 0:
        validators.append(_check_budget(budget))
        cost_range = (budget * PROMPT_BUDGET_RANGE[0], budget * PROMPT_BUDGET_RANGE[1])

    prompt = build_billing_prompt(
        profile,
        provider_name=provider.display_name,
        service_examples=provider.service_examples,
        region=provider.region,
        month=billing_month,
        cost_range=cost_range,
    )
    return generate_json(
        client,
        task="mock billing",
        system_prompt=BILLING_SYSTEM_PROMPT,
        user_prompt=prompt,
        schema=MOCK_BILLING_SCHEMA,
        validators=validators,
        normalizer=normalize_billing,
        max_retries=max_retries,
    )
