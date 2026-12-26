"""Shared fixtures: a scripted fake LLM and realistic sample data."""

from __future__ import annotations

import json
from typing import Any

import pytest


class FakeLLMClient:
    """Returns scripted responses in order and records every prompt it receives."""

    model = "fake/test-model"

    def __init__(self, responses: list[Any]) -> None:
        self._responses = [r if isinstance(r, str) else json.dumps(r) for r in responses]
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]]) -> str:
        self.calls.append(messages)
        if not self._responses:
            raise AssertionError("FakeLLMClient ran out of scripted responses")
        return self._responses.pop(0)


@pytest.fixture
def profile() -> dict[str, Any]:
    return {
        "name": "Ecommerce Market Analysis Tool",
        "budget_inr_per_month": 3000,
        "description": "Tracks the highest-selling e-commerce products each month.",
        "tech_stack": {
            "frontend": "react",
            "backend": "nodejs",
            "database": "mongodb",
            "proxy": "nginx",
            "hosting": "aws",
        },
        "non_functional_requirements": [],
    }


def _record(service: str, rid: str, category: str, cost: float, qty: float = 720,
            unit: str = "hours") -> dict[str, Any]:
    return {
        "month": "2025-01",
        "service": service,
        "resource_id": rid,
        "region": "ap-south-1",
        "usage_type": "standard",
        "usage_quantity": qty,
        "unit": unit,
        "cost_inr": cost,
        "desc": f"{service} {rid}",
        "category": category,
    }


@pytest.fixture
def billing() -> list[dict[str, Any]]:
    """12 records totalling INR 3,300 across all required categories."""
    return [
        _record("EC2", "web-01", "compute", 900),
        _record("EC2", "api-01", "compute", 600),
        _record("DocumentDB", "mongo-01", "database", 700),
        _record("DocumentDB", "mongo-backup", "database", 100, 50, "GB-month"),
        _record("S3", "assets", "storage", 150, 60, "GB-month"),
        _record("EBS", "web-01-vol", "storage", 100, 40, "GB-month"),
        _record("CloudFront", "cdn-01", "networking", 250, 100, "GB"),
        _record("Elastic Load Balancing", "alb-01", "networking", 150),
        _record("Data Transfer", "egress", "networking", 80, 40, "GB"),
        _record("Route 53", "zone-01", "networking", 50, 1, "hosted zones"),
        _record("CloudWatch", "logs", "monitoring", 120, 10, "GB"),
        _record("CloudWatch", "alarms", "monitoring", 100, 10, "alarms"),
    ]


def _rec(title: str, service: str, current: float, savings: float, rtype: str,
         providers: list[str]) -> dict[str, Any]:
    return {
        "title": title,
        "service": service,
        "current_cost": current,
        "potential_savings": savings,
        "recommendation_type": rtype,
        "description": f"{title} to reduce cost.",
        "implementation_effort": "low",
        "risk_level": "low",
        "steps": ["Assess usage", "Apply change", "Monitor"],
        "cloud_providers": providers,
    }


@pytest.fixture
def recommendations_response() -> dict[str, Any]:
    return {
        "recommendations": [
            _rec("Right-size EC2 instances", "EC2", 1500, 500, "right_sizing", ["AWS", "Azure", "GCP"]),
            _rec("Use Savings Plans for EC2", "EC2", 1500, 400, "reserved_instances", ["AWS"]),
            _rec("Self-host MongoDB on a VM", "DocumentDB", 800, 350, "open_source", ["Open Source"]),
            _rec("Use Cloudflare free CDN", "CloudFront", 250, 250, "free_tier", ["Cloudflare"]),
            _rec("Replace CloudWatch with Prometheus", "CloudWatch", 220, 150, "open_source",
                 ["Open Source"]),
            _rec("Move cold assets to S3 IA", "S3", 150, 50, "cost_effective_storage",
                 ["AWS", "GCP"]),
        ]
    }
