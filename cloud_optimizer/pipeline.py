"""Orchestrates the three pipeline steps and persists every artifact to disk.

    project_description.txt
        -> [LLM] project_profile.json
        -> [LLM] mock_billing.json
        -> [Python analysis + LLM recommendations] cost_optimization_report.json
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .billing_generator import generate_billing
from .config import Settings
from .cost_analyzer import analyze_costs, build_report, generate_recommendations
from .exceptions import CostOptimizerError
from .llm_client import LLMClient
from .profile_extractor import extract_profile
from .storage import Workspace, read_json, read_text, write_json, write_text

ClientFactory = Callable[[], LLMClient]
ProgressCallback = Callable[[str], None]

_HINT_DESCRIPTION = "Use menu option 1 to enter a project description."
_HINT_PIPELINE = "Use menu option 2 to run the complete cost analysis."


class CostOptimizerPipeline:
    """High-level operations used by the CLI.

    The LLM client is created lazily through ``client_factory``, so actions that
    only read existing files (view, export) work without an API token.
    """

    def __init__(
        self,
        settings: Settings,
        client_factory: ClientFactory,
        progress: ProgressCallback | None = None,
    ) -> None:
        self.settings = settings
        self.workspace = Workspace(settings.output_dir)
        self._client_factory = client_factory
        self._client: LLMClient | None = None
        self._progress = progress or (lambda message: None)

    @property
    def client(self) -> LLMClient:
        if self._client is None:
            self._client = self._client_factory()
        return self._client

    # ----------------------------------------------------------------- steps

    def save_description(self, description: str) -> None:
        text = description.strip()
        if not text:
            raise CostOptimizerError("The project description is empty.")
        write_text(self.workspace.description, text + "\n")

    def extract_profile(self) -> dict[str, Any]:
        description = read_text(self.workspace.description, hint=_HINT_DESCRIPTION)
        self._progress("Extracting project profile with the LLM...")
        profile = extract_profile(self.client, description, max_retries=self.settings.max_retries)
        write_json(self.workspace.profile, profile)
        return profile

    def generate_billing(self, profile: dict[str, Any]) -> list[dict[str, Any]]:
        self._progress("Generating synthetic billing data with the LLM...")
        billing = generate_billing(self.client, profile, max_retries=self.settings.max_retries)
        write_json(self.workspace.billing, billing)
        return billing

    def analyze(self, profile: dict[str, Any], billing: list[dict[str, Any]]) -> dict[str, Any]:
        self._progress("Analysing costs against the budget...")
        analysis = analyze_costs(profile, billing)
        self._progress("Generating optimisation recommendations with the LLM...")
        recommendations = generate_recommendations(
            self.client, profile, billing, analysis, max_retries=self.settings.max_retries
        )
        report = build_report(profile, analysis, recommendations, model=self.client.model)
        write_json(self.workspace.report, report)
        return report

    def run_all(self) -> dict[str, Any]:
        """Run every step. Re-uses the profile if it is newer than the description."""
        profile = self._current_profile() or self.extract_profile()
        billing = self.generate_billing(profile)
        return self.analyze(profile, billing)

    # --------------------------------------------------------------- loaders

    def load_profile(self) -> dict[str, Any]:
        return read_json(self.workspace.profile, hint=_HINT_DESCRIPTION)

    def load_billing(self) -> list[dict[str, Any]]:
        return read_json(self.workspace.billing, hint=_HINT_PIPELINE)

    def load_report(self) -> dict[str, Any]:
        return read_json(self.workspace.report, hint=_HINT_PIPELINE)

    def _current_profile(self) -> dict[str, Any] | None:
        """Return the saved profile only if it was generated from the current description."""
        description, profile = self.workspace.description, self.workspace.profile
        if not description.is_file():
            raise CostOptimizerError(f"No project description found. {_HINT_DESCRIPTION}")
        if profile.is_file() and profile.stat().st_mtime >= description.stat().st_mtime:
            self._progress("Re-using the existing project profile.")
            return self.load_profile()
        return None
