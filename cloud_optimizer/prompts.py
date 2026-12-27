"""Prompt templates for each LLM-driven step.

Keeping every prompt in one module makes them easy to review and tune
without reading through pipeline code.
"""

from __future__ import annotations

import json
from typing import Any

from .schemas import (
    BILLING_CATEGORIES,
    MAX_BILLING_RECORDS,
    MAX_RECOMMENDATIONS,
    MIN_BILLING_RECORDS,
    MIN_RECOMMENDATIONS,
    RECOMMENDATION_TYPES,
    REQUIRED_BILLING_CATEGORIES,
)

# --------------------------------------------------------------------------- #
# 1. Project profile extraction
# --------------------------------------------------------------------------- #

PROFILE_SYSTEM_PROMPT = (
    "You are a senior cloud solutions architect. You read informal project descriptions "
    "and convert them into a precise, structured JSON project profile. "
    "You never invent technologies the user did not mention or clearly imply."
)

_PROFILE_EXAMPLE = {
    "name": "Ecommerce Market Analysis Tool",
    "budget_inr_per_month": 3000,
    "description": (
        "A market analysis tool for e-commerce that tracks the highest-selling products "
        "each month."
    ),
    "tech_stack": {
        "frontend": "react",
        "backend": "nodejs",
        "database": "mongodb",
        "proxy": "nginx",
        "hosting": "aws",
    },
    "non_functional_requirements": [],
    "expected_monthly_users": None,
}


def build_profile_prompt(description: str) -> str:
    return f"""Extract a structured project profile from the project description below.

Return one JSON object with exactly these keys:
- "name": short, title-cased project name (string).
- "budget_inr_per_month": monthly budget in Indian Rupees as a plain number.
  Convert shorthand ("50k" = 50000, "1.5 lakh" = 150000). Convert other currencies to INR
  (1 USD = 83 INR, 1 EUR = 90 INR, 1 GBP = 105 INR). Convert yearly budgets to monthly.
  If no budget is mentioned, use 0.
- "description": 1-3 sentence summary of what is being built (string).
- "tech_stack": object mapping a lowercase component role (for example "frontend",
  "backend", "database", "cache", "queue", "proxy", "storage", "cdn", "hosting",
  "monitoring", "analytics") to the technology chosen for it (lowercase string).
  Include only components that the description mentions or clearly implies.
- "non_functional_requirements": list of short lowercase strings such as "scalability",
  "high availability", "cost efficiency", "security". Use [] if none are mentioned.
- "expected_monthly_users": integer number of users per month if stated, otherwise null.

Example output for a different project:
{json.dumps(_PROFILE_EXAMPLE, indent=2)}

Project description:
\"\"\"
{description.strip()}
\"\"\""""


# --------------------------------------------------------------------------- #
# 2. Synthetic billing generation
# --------------------------------------------------------------------------- #

BILLING_SYSTEM_PROMPT = (
    "You are a cloud billing data generator used for FinOps testing. You produce "
    "realistic monthly cloud billing line items whose services, usage quantities, units "
    "and INR costs are consistent with real-world cloud pricing."
)


def build_billing_prompt(
    profile: dict[str, Any],
    *,
    provider_name: str,
    service_examples: str,
    region: str,
    month: str,
    cost_range: tuple[float, float] | None,
) -> str:
    example_record = {
        "month": month,
        "service": service_examples.split(",")[0].strip(),
        "resource_id": "web-server-01",
        "region": region,
        "usage_type": "Linux on-demand instance",
        "usage_quantity": 720,
        "unit": "hours",
        "cost_inr": 900,
        "desc": "Web server",
        "category": "compute",
    }
    if cost_range:
        low, high = cost_range
        budget_rule = (
            f"- The monthly budget is INR {profile['budget_inr_per_month']:,.0f}. The SUM of all "
            f"cost_inr values must be between {low:,.0f} and {high:,.0f} - close to the budget, "
            "and a small overrun is realistic. Add the numbers up before answering."
        )
    else:
        budget_rule = (
            "- No budget was given: make the total typical for a small production deployment "
            "of this architecture (roughly INR 5,000 to 20,000 per month)."
        )

    return f"""Generate synthetic cloud billing data for ONE month for the project below.

Project profile:
{json.dumps(profile, indent=2)}

Cloud provider: {provider_name}
Use real {provider_name} service names (for example: {service_examples}) and region "{region}".

Rules:
- Return a JSON object of the form {{"records": [...]}} containing {MIN_BILLING_RECORDS} to
  {MAX_BILLING_RECORDS} billing records.
- Every record is for month "{month}".
- Every record has exactly these keys: month, service, resource_id, region, usage_type,
  usage_quantity, unit, cost_inr, desc, category.
- "category" is one of: {", ".join(BILLING_CATEGORIES)}.
  Include at least one record in EACH of: {", ".join(REQUIRED_BILLING_CATEGORIES)}.
- Map every technology in tech_stack to the resource that would run it (for example a
  MongoDB database becomes a managed document database or a VM running MongoDB).
- usage_quantity must match its unit (at most 744 hours per resource per month; storage in
  GB-month; traffic in GB; requests in millions).
- cost_inr must be consistent with usage_quantity and typical {provider_name} pricing in INR.
- resource_id values are unique, lowercase and descriptive (for example "api-server-01").
{budget_rule}

Example record:
{json.dumps(example_record, indent=2)}"""


# --------------------------------------------------------------------------- #
# 3. Cost optimization recommendations
# --------------------------------------------------------------------------- #

RECOMMENDATION_SYSTEM_PROMPT = (
    "You are a senior FinOps consultant with deep, hands-on knowledge of AWS, Azure, GCP "
    "pricing and open-source alternatives. You give specific, realistic, actionable cost "
    "optimization advice and state risks honestly."
)


def build_recommendation_prompt(
    profile: dict[str, Any],
    billing: list[dict[str, Any]],
    analysis: dict[str, Any],
) -> str:
    service_lines = "\n".join(
        f"- {service}: {cost:,.0f}" for service, cost in analysis["service_costs"].items()
    )
    line_items = "\n".join(
        f"- [{r['category']}] {r['service']} {r['resource_id']}: {r['usage_type']}, "
        f"{r['usage_quantity']} {r['unit']}, INR {r['cost_inr']:,.0f} - {r['desc']}"
        for r in billing
    )
    variance = analysis["budget_variance"]
    budget_status = (
        f"OVER budget by INR {variance:,.0f}" if analysis["is_over_budget"]
        else f"under budget by INR {abs(variance):,.0f}"
    )
    nfrs = ", ".join(profile.get("non_functional_requirements") or []) or "none stated"

    return f"""Recommend cost optimizations for this project.

Project: {profile['name']}
Summary: {profile['description']}
Tech stack: {json.dumps(profile['tech_stack'])}
Non-functional requirements: {nfrs}
Monthly budget: INR {analysis['budget']:,.0f}
Current monthly cost: INR {analysis['total_monthly_cost']:,.0f} ({budget_status})

Monthly cost by service (INR):
{service_lines}

Billing line items:
{line_items}

Return a JSON object of the form {{"recommendations": [...]}} with {MIN_RECOMMENDATIONS} to
{MAX_RECOMMENDATIONS} recommendations, ordered by potential_savings (highest first).
Each recommendation has exactly these keys:
- "title": short imperative title.
- "service": exactly one of the service names listed under "Monthly cost by service".
- "current_cost": that service's monthly cost from the list above (number).
- "potential_savings": realistic monthly INR savings (number, never more than current_cost).
- "recommendation_type": one of {", ".join(RECOMMENDATION_TYPES)}.
- "description": 1-2 sentences naming the concrete alternative and why it saves money.
- "implementation_effort": "low", "medium" or "high".
- "risk_level": "low", "medium" or "high".
- "steps": 3 to 5 concrete implementation steps (strings).
- "cloud_providers": providers where this applies, using "AWS", "Azure", "GCP",
  "Open Source" or another named provider (for example "DigitalOcean", "Cloudflare").

Requirements:
- Be specific: name instance families, managed-service equivalents on AWS / Azure / GCP,
  and open-source tools (for example Prometheus + Grafana, PostgreSQL, MinIO, Nginx).
- Cover multiple clouds: across all recommendations, mention AWS, Azure and GCP.
- Include at least one "open_source" or "free_tier" recommendation that replaces a paid
  service with a free or open-source alternative.
- Focus first on the most expensive services.
- Respect the non-functional requirements and reflect trade-offs in risk_level."""
