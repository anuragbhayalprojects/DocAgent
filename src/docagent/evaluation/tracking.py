"""Run Tracker and Reproducibility Store for Evaluation & Benchmarks (Phase 2E).

Persists execution runs, git commit provenance, configuration hashes, environment
metadata, and metric artifacts for rigorous versioned reproducibility.
"""

from __future__ import annotations

import json
import logging
import subprocess
from pathlib import Path
from typing import Any

from docagent.evaluation.models import EvaluationResult

logger = logging.getLogger("docagent.evaluation.tracking")


def get_current_git_commit() -> str:
    """Safely obtain current Git commit hash if in a repository."""
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL, timeout=2.0
        )
        return out.decode("utf-8").strip()
    except Exception:
        return "unknown_revision"


def get_default_tracking_dir() -> Path:
    """Resolve default tracking store directory."""
    return Path("data/artifacts/evaluation_runs")


class RunTracker:
    """Manages persistent record-keeping for evaluation and benchmark executions."""

    def __init__(self, store_dir: Path | str | None = None) -> None:
        self.store_dir = Path(store_dir) if store_dir else get_default_tracking_dir()
        self.store_dir.mkdir(parents=True, exist_ok=True)

    def save_evaluation_run(self, result: EvaluationResult) -> Path:
        """Persist an EvaluationResult with git commit provenance to JSON store."""
        run_file = self.store_dir / f"{result.run_id}.json"

        # Enrich environment with git revision
        data = result.model_dump(mode="json")
        data["git_commit"] = get_current_git_commit()

        with open(run_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        logger.info("Saved evaluation run '%s' to %s", result.run_id, run_file)
        return run_file

    def get_evaluation_run(self, run_id: str) -> EvaluationResult | None:
        """Load an EvaluationResult by run_id."""
        run_file = self.store_dir / f"{run_id}.json"
        if not run_file.exists():
            return None
        with open(run_file, encoding="utf-8") as f:
            data = json.load(f)
        return EvaluationResult.model_validate(data)

    def list_evaluation_runs(self) -> list[dict[str, Any]]:
        """List summary metadata for all persisted evaluation runs."""
        summaries = []
        for p in sorted(self.store_dir.glob("*.json"), reverse=True):
            try:
                with open(p, encoding="utf-8") as f:
                    d = json.load(f)
                summaries.append(
                    {
                        "run_id": d.get("run_id"),
                        "dataset_id": d.get("dataset_id"),
                        "overall_score": d.get("overall_score"),
                        "evaluated_at": d.get("evaluated_at"),
                        "document_count": d.get("document_count"),
                        "git_commit": d.get("git_commit"),
                        "path": str(p),
                    }
                )
            except Exception as e:
                logger.warning("Could not read evaluation run summary from %s: %s", p, e)
        return summaries

    def list_runs(self) -> list[str]:
        """List all run IDs in the tracking store."""
        return [s["run_id"] for s in self.list_evaluation_runs() if s.get("run_id")]
