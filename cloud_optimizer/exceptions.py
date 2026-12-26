"""Exception hierarchy for the Cloud Cost Optimizer.

Every error raised intentionally by the application derives from
:class:`CostOptimizerError`, so the CLI can catch one type, show a clear
message and keep the menu running.
"""

from __future__ import annotations


class CostOptimizerError(Exception):
    """Base class for all expected application errors."""


class ConfigurationError(CostOptimizerError):
    """Raised when required configuration (e.g. the API token) is missing or invalid."""


class MissingArtifactError(CostOptimizerError):
    """Raised when a pipeline step needs a file that has not been generated yet."""


class LLMError(CostOptimizerError):
    """Raised when the LLM provider cannot be reached or returns an empty answer."""


class LLMResponseError(LLMError):
    """Raised when the LLM keeps returning output that is not valid for the task.

    Attributes:
        task: Human-readable name of the step that failed (e.g. "project profile").
        errors: Validation errors from the final attempt.
        raw_response: The last raw text returned by the model, for debugging.
    """

    def __init__(self, task: str, errors: list[str], raw_response: str, attempts: int) -> None:
        self.task = task
        self.errors = errors
        self.raw_response = raw_response
        self.attempts = attempts
        details = "\n".join(f"  - {error}" for error in errors)
        super().__init__(
            f"The LLM returned an invalid {task} after {attempts} attempt(s):\n{details}"
        )
