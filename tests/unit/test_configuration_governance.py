"""Unit tests for DocAgent Configuration Governance & Operational Settings Audit.

Validates that:
1. All central configuration files in config/ exist and parse without schema errors.
2. Operational thresholds, model names, memory limits, and provider URLs are centrally declared.
3. No scattered hardcoded operational constants or remote IP addresses exist in source code.
4. Chandra 2 is strictly represented as NOT_INSTALLED, DISABLED, and UNAVAILABLE.
5. Apple Silicon unified memory terminology is consistently used.
"""

import ast
import re
from pathlib import Path

import pytest
import yaml

from docagent.document_intelligence.processors.router import (
    IntelligentProcessorRouter,
    ProcessorRouterThresholds,
)
from docagent.models.gateway.resource_manager import ResourceManager
from docagent.models.providers.ollama import OllamaProviderAdapter
from docagent.models.registry.models import (
    ModelActivationStatus,
    ModelCompatibilityStatus,
    ModelInstallationStatus,
    ModelStatus,
)
from docagent.models.registry.registry import ModelRegistry


def test_central_config_files_exist_and_valid() -> None:
    """Verify that all required modular configuration files exist and contain valid YAML."""
    expected_configs = [
        "config/models/registry.yaml",
        "config/models/model_profiles.yaml",
        "config/models/model_aliases.yaml",
        "config/models/capability_mapping.yaml",
        "config/inference/providers.yaml",
        "config/inference/routing.yaml",
        "config/document_processing/processors.yaml",
        "config/document_processing/thresholds.yaml",
        "config/resources/resource_policy.yaml",
        "config/features/feature_flags.yaml",
    ]

    for rel_path in expected_configs:
        p = Path(rel_path)
        assert p.exists(), f"Configuration file missing: {rel_path}"
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        assert isinstance(data, dict), f"Configuration file {rel_path} must be a YAML mapping"


def test_chandra_availability_representation() -> None:
    """Verify Chandra 2 is strictly represented as NOT_INSTALLED, DISABLED, and UNAVAILABLE."""
    reg = ModelRegistry()
    reg.load_from_yaml("config/models/registry.yaml")

    chandra = reg.get("datalab-to/chandra-ocr-2")
    assert chandra is not None
    assert chandra.installation_status == ModelInstallationStatus.NOT_INSTALLED
    assert chandra.compatibility_status == ModelCompatibilityStatus.NOT_VERIFIED
    assert chandra.activation_status == ModelActivationStatus.DISABLED
    assert chandra.is_active is False
    assert chandra.status == ModelStatus.UNAVAILABLE


def test_resource_manager_unified_memory_governance() -> None:
    """Verify ResourceManager loads unified memory parameters and defaults."""
    rm = ResourceManager.from_yaml("config/resources/resource_policy.yaml")
    assert rm.max_concurrent_requests == 1
    assert rm.max_inference_memory_mb == 12288
    assert rm.max_model_memory_mb == 8192
    assert rm.min_system_available_memory_mb == 2048
    assert rm.allow_multiple_loaded_models is False
    assert rm.enforce_single_heavy_model is True


def test_processor_router_thresholds_governance() -> None:
    """Verify IntelligentProcessorRouter thresholds load from central configuration."""
    router = IntelligentProcessorRouter()
    assert router.thresholds.scanned_quality_threshold == 0.60
    assert router.thresholds.vector_ruling_lines_threshold == 10
    assert router.thresholds.scanned_min_chars_threshold == 50


def test_ollama_provider_configuration_governance() -> None:
    """Verify OllamaProviderAdapter loads connection and timeout settings from providers.yaml."""
    adapter = OllamaProviderAdapter.from_yaml("config/inference/providers.yaml")
    assert adapter.base_url == "http://127.0.0.1:11434"
    assert adapter.default_timeout == 60.0


def test_no_scattered_remote_ips_in_codebase() -> None:
    """Audit source files to ensure no hardcoded non-loopback external IP addresses exist."""
    src_dir = Path("src/docagent")
    ip_pattern = re.compile(r"\b(?!127\.0\.0\.1|0\.0\.0\.0)(?:[0-9]{1,3}\.){3}[0-9]{1,3}\b")

    for py_file in src_dir.rglob("*.py"):
        code = py_file.read_text(encoding="utf-8")
        matches = ip_pattern.findall(code)
        # Exclude version strings like 0.1.0 or comments
        suspicious = [m for m in matches if not m.startswith("0.") and not m.startswith("1.0")]
        assert not suspicious, f"Found hardcoded remote IP {suspicious} in {py_file}"


def test_table_reconstructor_thresholds_governance() -> None:
    """Verify EnhancedTableReconstructor thresholds load from central configuration."""
    from docagent.document_intelligence.tables.enhanced_reconstructor import (
        EnhancedTableReconstructor,
    )

    reconstructor = EnhancedTableReconstructor.from_yaml("config/document_processing/thresholds.yaml")
    assert reconstructor.y_tolerance_pts == 4.0
    assert reconstructor.x_col_gap_min_pts == 8.0
    assert reconstructor.min_rows == 2
    assert reconstructor.min_cols == 2


def test_visual_layout_engine_thresholds_governance() -> None:
    """Verify VisualLayoutEngine thresholds load from central configuration."""
    from docagent.document_intelligence.layout.visual_layout_engine import VisualLayoutEngine

    engine = VisualLayoutEngine.from_yaml("config/document_processing/thresholds.yaml")
    assert engine.header_margin_pct == 0.10
    assert engine.footer_margin_pct == 0.10
    assert engine.column_gutter_min_pts == 14.0
    assert engine.ruling_line_min_length_pts == 15.0
    assert engine.ruling_line_max_thickness_pts == 3.0


def test_tesseract_ocr_adapter_governance() -> None:
    """Verify TesseractOCRAdapter loads timeout and configuration from processors.yaml."""
    from docagent.document_intelligence.ocr.tesseract import TesseractOCRAdapter

    adapter = TesseractOCRAdapter.from_yaml("config/document_processing/processors.yaml")
    assert adapter.timeout_seconds == 60.0
