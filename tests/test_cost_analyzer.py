import pytest

from cloud_optimizer.cost_analyzer import (
    analyze_costs,
    build_report,
    generate_recommendations,
    normalize_recommendations,
    summarize,
)
from tests.conftest import FakeLLMClient


def test_analyze_costs_totals_and_variance(profile, billing):
    analysis = analyze_costs(profile, billing)
    assert analysis["total_monthly_cost"] == 3300
    assert analysis["budget"] == 3000
    assert analysis["budget_variance"] == 300
    assert analysis["is_over_budget"] is True
    assert analysis["service_costs"]["EC2"] == 1500
    assert list(analysis["service_costs"])[0] == "EC2"  # Sorted by cost, descending.
    assert analysis["high_cost_services"] == {"EC2": 1500}
    assert analysis["category_costs"]["networking"] == 530


def test_analyze_costs_averages_multiple_months(profile, billing):
    second_month = [{**r, "month": "2025-02"} for r in billing]
    analysis = analyze_costs(profile, billing + second_month)
    assert analysis["total_monthly_cost"] == 3300
    assert analysis["billing_months"] == ["2025-01", "2025-02"]


def test_analyze_costs_without_budget(profile, billing):
    profile["budget_inr_per_month"] = 0
    analysis = analyze_costs(profile, billing)
    assert analysis["is_over_budget"] is False
    assert analysis["budget_utilization_pct"] is None


def test_analyze_costs_rejects_empty_billing(profile):
    with pytest.raises(ValueError):
        analyze_costs(profile, [])


def test_normalize_recommendations_aliases():
    data = normalize_recommendations([{
        "recommendation_type": "Cost-Effective Storage",
        "implementation_effort": "Low",
        "risk_level": "HIGH",
        "cloud_providers": ["Google Cloud", "amazon web services", "AWS"],
        "potential_savings": "₹500",
    }])
    rec = data["recommendations"][0]
    assert rec["recommendation_type"] == "cost_effective_storage"
    assert rec["implementation_effort"] == "low"
    assert rec["risk_level"] == "high"
    assert rec["cloud_providers"] == ["GCP", "AWS"]
    assert rec["potential_savings"] == 500


def test_recommendations_are_reconciled_with_billing(profile, billing, recommendations_response):
    # The model overstates CloudFront's cost and savings; both must be corrected.
    recommendations_response["recommendations"][3]["current_cost"] = 9999
    recommendations_response["recommendations"][3]["potential_savings"] = 9999
    analysis = analyze_costs(profile, billing)
    recs = generate_recommendations(FakeLLMClient([recommendations_response]), profile, billing, analysis)

    cdn = next(r for r in recs if r["service"] == "CloudFront")
    assert cdn["current_cost"] == 250
    assert cdn["potential_savings"] == 250
    savings = [r["potential_savings"] for r in recs]
    assert savings == sorted(savings, reverse=True)


def test_recommendations_require_multi_cloud(profile, billing, recommendations_response):
    aws_only = {"recommendations": [
        {**rec, "cloud_providers": ["AWS"]} for rec in recommendations_response["recommendations"]
    ]}
    client = FakeLLMClient([aws_only, recommendations_response])
    generate_recommendations(client, profile, billing, analyze_costs(profile, billing))
    assert "multi-cloud" in client.calls[1][-1]["content"]


def test_recommendations_require_known_services(profile, billing, recommendations_response):
    bad = {"recommendations": [
        {**rec, "service": "Kubernetes"} if i == 0 else rec
        for i, rec in enumerate(recommendations_response["recommendations"])
    ]}
    client = FakeLLMClient([bad, recommendations_response])
    generate_recommendations(client, profile, billing, analyze_costs(profile, billing))
    assert "Kubernetes" in client.calls[1][-1]["content"]


def test_summary_counts_best_recommendation_per_service(profile, billing, recommendations_response):
    analysis = analyze_costs(profile, billing)
    recs = recommendations_response["recommendations"]
    summary = summarize(recs, analysis)

    assert summary["total_potential_savings"] == 1700  # Every recommendation added up.
    # EC2 has two alternatives (500 and 400): only the best one counts as achievable.
    assert summary["estimated_achievable_savings"] == 1300
    assert summary["projected_monthly_cost"] == 2000
    assert summary["projected_within_budget"] is True
    assert summary["recommendations_count"] == 6
    assert summary["high_impact_recommendations"] == 3  # >= 330 savings (10% of 3300).


def test_build_report_shape(profile, billing, recommendations_response):
    analysis = analyze_costs(profile, billing)
    report = build_report(profile, analysis, recommendations_response["recommendations"], model="m")
    assert set(report) == {
        "project_name", "generated_at", "llm_model", "analysis", "recommendations", "summary"
    }
    assert report["project_name"] == profile["name"]
