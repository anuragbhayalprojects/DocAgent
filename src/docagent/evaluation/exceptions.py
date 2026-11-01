"""Exceptions for Evaluation Harness and Benchmarking (Phase 2E)."""

from __future__ import annotations

from typing import Any


class EvaluationError(Exception):
    """Base exception for evaluation harness failures."""

    def __init__(
        self, message: str, code: str = "EVALUATION_ERROR", details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details or {}


class DatasetNotFoundError(EvaluationError):
    """Raised when an evaluation dataset cannot be located."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="DATASET_NOT_FOUND", details=details)


class IncompatibleDatasetError(EvaluationError):
    """Raised when comparing evaluation runs against mismatched datasets or metric definitions."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="INCOMPATIBLE_DATASET", details=details)


class MetricCalculationError(EvaluationError):
    """Raised when an evaluation metric encounters invalid ground truth or candidate data."""

    def __init__(
        self, message: str, metric_name: str, details: dict[str, Any] | None = None
    ) -> None:
        d = details or {}
        d["metric_name"] = metric_name
        super().__init__(message, code="METRIC_CALCULATION_ERROR", details=d)
        self.metric_name = metric_name


class GroundTruthError(EvaluationError):
    """Raised when ground-truth reference data is malformed or invalid."""

    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, code="GROUND_TRUTH_ERROR", details=details)
