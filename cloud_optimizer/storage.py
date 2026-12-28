"""File locations and JSON/text persistence for pipeline artifacts."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .exceptions import CostOptimizerError, MissingArtifactError

DESCRIPTION_FILE = "project_description.txt"
PROFILE_FILE = "project_profile.json"
BILLING_FILE = "mock_billing.json"
REPORT_FILE = "cost_optimization_report.json"
EXPORTS_DIR = "exports"


@dataclass(frozen=True)
class Workspace:
    """Paths of every artifact the pipeline reads or writes."""

    root: Path

    @property
    def description(self) -> Path:
        return self.root / DESCRIPTION_FILE

    @property
    def profile(self) -> Path:
        return self.root / PROFILE_FILE

    @property
    def billing(self) -> Path:
        return self.root / BILLING_FILE

    @property
    def report(self) -> Path:
        return self.root / REPORT_FILE

    @property
    def exports(self) -> Path:
        return self.root / EXPORTS_DIR


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read_text(path: Path, *, hint: str) -> str:
    """Read a UTF-8 text file; ``hint`` tells the user how to create it if missing."""
    if not path.is_file():
        raise MissingArtifactError(f"{path.name} not found in {path.parent}. {hint}")
    return path.read_text(encoding="utf-8")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def read_json(path: Path, *, hint: str) -> Any:
    """Read a JSON file, raising a readable error if it is missing or corrupt."""
    text = read_text(path, hint=hint)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise CostOptimizerError(f"{path.name} is not valid JSON ({exc}). {hint}") from exc
