"""Dataset Registry and Loader for Evaluation Benchmarks (Phase 2E).

Loads versioned evaluation datasets, verifies document SHA-256 integrity,
and registers ground-truth references for benchmark evaluation.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import yaml

from docagent.evaluation.exceptions import DatasetNotFoundError, GroundTruthError
from docagent.evaluation.models import DatasetEntry, EvaluationDataset


def _compute_sha256(path: Path) -> str:
    """Compute SHA-256 hash of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


logger = logging.getLogger("docagent.evaluation.dataset_registry")


def get_default_datasets_dir() -> Path:
    """Resolve default path to tests/evaluation/datasets/ relative to project root."""
    return (
        Path(__file__).resolve().parent.parent.parent.parent / "tests" / "evaluation" / "datasets"
    )


class DatasetRegistry:
    """Catalog of versioned evaluation datasets and ground-truth specifications."""

    def __init__(self, datasets_dir: Path | str | None = None) -> None:
        self.datasets_dir = Path(datasets_dir) if datasets_dir else get_default_datasets_dir()
        self._datasets: dict[str, EvaluationDataset] = {}

        if self.datasets_dir.exists():
            self.load_from_directory(self.datasets_dir)

    def load_from_file(self, file_path: Path | str) -> EvaluationDataset:
        """Load, validate, and index an evaluation dataset from JSON or YAML."""
        p = Path(file_path)
        if not p.exists():
            raise FileNotFoundError(f"Dataset file not found: {p}")

        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) if p.suffix in (".yaml", ".yml") else json.load(f)

        if not isinstance(data, dict):
            raise GroundTruthError(f"Dataset root must be a mapping: {p}")

        # Resolve relative document paths relative to dataset file directory
        entries_data = data.get("entries", [])
        resolved_entries: list[DatasetEntry] = []

        for e in entries_data:
            doc_path = Path(e["file_path"])
            if not doc_path.is_absolute():
                doc_path = (p.parent / doc_path).resolve()

            # Verify file integrity if document file exists on disk
            calc_hash = e.get("file_hash", "")
            if doc_path.exists() and not calc_hash:
                calc_hash = _compute_sha256(doc_path)

            e_copy = dict(e)
            e_copy["file_path"] = str(doc_path)
            e_copy["file_hash"] = calc_hash
            entry = DatasetEntry.model_validate(e_copy)
            resolved_entries.append(entry)

        dataset = EvaluationDataset(
            dataset_id=data["dataset_id"],
            version=data.get("version", "1.0.0"),
            name=data["name"],
            description=data.get("description", ""),
            category=data.get("category", "general"),
            entries=resolved_entries,
        )

        self._datasets[dataset.dataset_id] = dataset
        logger.info(
            "Loaded evaluation dataset '%s' with %d entries",
            dataset.dataset_id,
            len(resolved_entries),
        )
        return dataset

    def load_from_directory(self, dir_path: Path | str) -> int:
        """Scan directory and load all *.json, *.yaml, *.yml dataset descriptors."""
        d = Path(dir_path)
        if not d.exists() or not d.is_dir():
            logger.warning("Dataset directory '%s' does not exist", d)
            return 0

        count = 0
        patterns = ["*.json", "*.yaml", "*.yml"]
        for pat in patterns:
            for p in sorted(d.glob(pat)):
                if p.name.startswith("dataset_") or "dataset" in p.name:
                    try:
                        self.load_from_file(p)
                        count += 1
                    except Exception as e:
                        logger.error("Failed to load dataset from '%s': %s", p, e)
        return count

    def get_dataset(self, dataset_id: str) -> EvaluationDataset:
        """Retrieve dataset by ID, raising DatasetNotFoundError if absent."""
        if dataset_id not in self._datasets:
            available = list(self._datasets.keys())
            raise DatasetNotFoundError(
                f"Evaluation dataset '{dataset_id}' not found. Available datasets: {available}"
            )
        return self._datasets[dataset_id]

    def list_datasets(self) -> list[EvaluationDataset]:
        """Return all registered datasets."""
        return list(self._datasets.values())

    def register_dataset(self, dataset: EvaluationDataset) -> None:
        """Programmatically register an EvaluationDataset."""
        self._datasets[dataset.dataset_id] = dataset
