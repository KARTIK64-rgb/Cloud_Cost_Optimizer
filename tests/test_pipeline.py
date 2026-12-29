"""End-to-end pipeline test with a scripted LLM (no network access)."""

import json
import os

import pytest

from cloud_optimizer.config import Settings
from cloud_optimizer.exceptions import MissingArtifactError
from cloud_optimizer.pipeline import CostOptimizerPipeline
from cloud_optimizer.report_exporter import export_report
from tests.conftest import FakeLLMClient


@pytest.fixture
def make_pipeline(tmp_path):
    def factory(client):
        settings = Settings(hf_token=None, output_dir=tmp_path, max_retries=1)
        return CostOptimizerPipeline(settings, client_factory=lambda: client)

    return factory


def test_full_pipeline_writes_all_artifacts(
    make_pipeline, profile, billing, recommendations_response, monkeypatch
):
    monkeypatch.setattr("cloud_optimizer.billing_generator.previous_month", lambda: "2025-01")
    client = FakeLLMClient([profile, billing, recommendations_response])
    pipeline = make_pipeline(client)

    pipeline.save_description("Hi, I want to build a market analysis tool... budget is 3000.")
    report = pipeline.run_all()

    ws = pipeline.workspace
    for path in (ws.description, ws.profile, ws.billing, ws.report):
        assert path.is_file(), path
    assert json.loads(ws.report.read_text(encoding="utf-8")) == report
    assert report["analysis"]["total_monthly_cost"] == 3300
    assert len(client.calls) == 3


def test_run_all_reuses_fresh_profile(make_pipeline, profile, billing, recommendations_response, monkeypatch):
    monkeypatch.setattr("cloud_optimizer.billing_generator.previous_month", lambda: "2025-01")
    pipeline = make_pipeline(FakeLLMClient([profile]))
    pipeline.save_description("description")
    pipeline.extract_profile()

    # Only billing + recommendations should be requested now.
    client = FakeLLMClient([billing, recommendations_response])
    pipeline._client = client
    pipeline.run_all()
    assert len(client.calls) == 2


def test_run_all_re_extracts_stale_profile(make_pipeline, profile, billing, recommendations_response, monkeypatch):
    monkeypatch.setattr("cloud_optimizer.billing_generator.previous_month", lambda: "2025-01")
    pipeline = make_pipeline(FakeLLMClient([profile]))
    pipeline.save_description("old description")
    pipeline.extract_profile()
    old = pipeline.workspace.profile.stat().st_mtime
    os.utime(pipeline.workspace.profile, (old - 10, old - 10))  # Description is now newer.

    client = FakeLLMClient([profile, billing, recommendations_response])
    pipeline._client = client
    pipeline.run_all()
    assert len(client.calls) == 3


def test_viewing_without_report_fails_clearly(make_pipeline):
    pipeline = make_pipeline(FakeLLMClient([]))
    with pytest.raises(MissingArtifactError, match="option 2"):
        pipeline.load_report()


def test_export_json_and_html(make_pipeline, profile, billing, recommendations_response, tmp_path, monkeypatch):
    monkeypatch.setattr("cloud_optimizer.billing_generator.previous_month", lambda: "2025-01")
    profile["name"] = "Shop <Analytics>"  # Must be HTML-escaped.
    pipeline = make_pipeline(FakeLLMClient([profile, billing, recommendations_response]))
    pipeline.save_description("description")
    report = pipeline.run_all()

    paths = export_report(report, tmp_path / "exports", profile=profile, billing=billing)
    json_path, html_path = paths
    assert json.loads(json_path.read_text(encoding="utf-8"))["project_name"] == "Shop <Analytics>"
    html = html_path.read_text(encoding="utf-8")
    assert "Shop &lt;Analytics&gt;" in html
    assert "Shop <Analytics>" not in html
    assert "Right-size EC2 instances" in html
