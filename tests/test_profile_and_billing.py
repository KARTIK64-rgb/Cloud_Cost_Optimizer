from datetime import date

import pytest

from cloud_optimizer.billing_generator import (
    detect_provider,
    generate_billing,
    normalize_billing,
    previous_month,
)
from cloud_optimizer.exceptions import CostOptimizerError, LLMResponseError
from cloud_optimizer.profile_extractor import extract_profile, normalize_profile
from tests.conftest import FakeLLMClient


# ---------------------------------------------------------------- profile

def test_extract_profile_normalises_llm_output(profile):
    messy = {
        **profile,
        "budget_inr_per_month": "₹3,000",
        "tech_stack": {"Frontend": "React", "Backend": "Node.js", "cache": ""},
        "non_functional_requirements": "Scalability, Security",
        "extra_field": "ignored",
    }
    result = extract_profile(FakeLLMClient([messy]), "some description")
    assert result["budget_inr_per_month"] == 3000
    assert result["tech_stack"] == {"frontend": "react", "backend": "node.js"}
    assert result["non_functional_requirements"] == ["scalability", "security"]
    assert "extra_field" not in result


def test_extract_profile_rejects_empty_description():
    with pytest.raises(CostOptimizerError):
        extract_profile(FakeLLMClient([]), "   ")


def test_extract_profile_fails_when_llm_never_complies():
    client = FakeLLMClient([{"name": "x"}] * 3)
    with pytest.raises(LLMResponseError):
        extract_profile(client, "desc", max_retries=2)


def test_normalize_profile_leaves_non_objects_for_schema():
    assert normalize_profile(["not", "an", "object"]) == ["not", "an", "object"]


# ---------------------------------------------------------------- billing

@pytest.mark.parametrize(
    ("hosting", "expected"),
    [("aws", "aws"), ("Microsoft Azure", "azure"), ("google cloud", "gcp"), ("on-prem", "aws")],
)
def test_detect_provider(profile, hosting, expected):
    profile["tech_stack"]["hosting"] = hosting
    profile["description"] = "A tool."
    assert detect_provider(profile).key == expected


def test_previous_month_crosses_year_boundary():
    assert previous_month(date(2026, 1, 15)) == "2025-12"


def test_normalize_billing_unwraps_and_cleans(billing):
    wrapped = {"records": [{**billing[0], "cost_inr": "1,200", "category": "Network", "x": 1}]}
    result = normalize_billing(wrapped)
    assert result[0]["cost_inr"] == 1200
    assert result[0]["category"] == "networking"
    assert "x" not in result[0]


def test_generate_billing_accepts_valid_records(profile, billing):
    result = generate_billing(FakeLLMClient([billing]), profile, month="2025-01")
    assert len(result) == 12


def test_generate_billing_retries_when_category_missing(profile, billing):
    no_monitoring = [r for r in billing if r["category"] != "monitoring"]
    no_monitoring += [{**billing[0], "resource_id": f"extra-{i}"} for i in range(2)]
    client = FakeLLMClient([no_monitoring, billing])
    generate_billing(client, profile, month="2025-01")
    assert "monitoring" in client.calls[1][-1]["content"]


def test_generate_billing_retries_when_total_ignores_budget(profile, billing):
    inflated = [{**r, "cost_inr": r["cost_inr"] * 10} for r in billing]
    client = FakeLLMClient([inflated, billing])
    generate_billing(client, profile, month="2025-01")
    assert "add up to" in client.calls[1][-1]["content"]


def test_generate_billing_rejects_too_few_records(profile, billing):
    client = FakeLLMClient([billing[:5]] * 3)
    with pytest.raises(LLMResponseError):
        generate_billing(client, profile, month="2025-01")
