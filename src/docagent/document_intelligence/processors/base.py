"""Base interfaces, data models, and contracts for Document AI processors.

Defines standardized contracts for Chandra OCR 2, Surya, Marker, and local
document intelligence engines conforming to Milestone Phase 2F/3A specifications.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum
from pathlib import Path
from typing import Any, Sequence

from pydantic import BaseModel, ConfigDict, Field

from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.extraction.models import (
    ExtractedBlock,
    ExtractedTable,
)
from docagent.document_intelligence.layout.models import LayoutRegion, RulingLine


class ProcessorType(StrEnum):
    """Categorization of document AI engines and model pipelines."""

    CHANDRA_OCR_2 = "chandra_ocr_2"
    SURYA_LAYOUT = "surya_layout"
    SURYA_TABLE = "surya_table"
    SURYA_FULL = "surya_full"
    MARKER_PDF = "marker_pdf"
    NATIVE_PDFIUM = "native_pdfium"
    DOCLING = "docling"


class ProcessorOperation(StrEnum):
    """Specific document intelligence operation requested from an adapter."""

    LAYOUT_ANALYSIS = "layout_analysis"
    TABLE_RECOGNITION = "table_recognition"
    OCR = "ocr"
    READING_ORDER = "reading_order"
    FULL_PAGE_EXTRACTION = "full_page_extraction"


class ProcessorStatus(StrEnum):
    """Execution status of an adapter run."""

    EXECUTED = "executed"
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"
    SKIPPED = "skipped"


class ProcessorMetadata(BaseModel):
    """Metadata describing a processor's identity, version, device, and constraints."""

    model_config = ConfigDict(frozen=True)

    processor_type: ProcessorType
    processor_name: str
    version: str
    model_id: str
    supported_operations: list[ProcessorOperation]
    execution_backend: str = "cpu"  # "mps", "cpu", "vllm", "llamacpp", "remote_api"
    memory_budget_mb: int = 2048
    is_local: bool = True
    is_external_allowed: bool = False
    requires_network: bool = False


class ProcessorExecutionResult(BaseModel):
    """Standardized output produced by any document AI processor adapter.

    Preserves raw model outputs separately for audit, while providing normalized
    CDO-compatible blocks, tables, layout regions, and genuine source coordinates.
    """

    model_config = ConfigDict(frozen=True)

    processor_type: ProcessorType
    processor_name: str
    page_number: int
    status: ProcessorStatus
    duration_ms: float = 0.0
    memory_peak_mb: float = 0.0

    # Normalized canonical structures
    blocks: list[ExtractedBlock] = Field(default_factory=list)
    tables: list[ExtractedTable] = Field(default_factory=list)
    layout_regions: list[LayoutRegion] = Field(default_factory=list)
    ruling_lines: list[RulingLine] = Field(default_factory=list)
    reading_order_block_ids: list[str] = Field(default_factory=list)

    # Reconstructed representations
    markdown: str = ""
    html: str = ""

    # Raw model outputs preserved for audit and multi-processor reconciliation
    raw_output: dict[str, Any] = Field(
        default_factory=dict, description="Complete raw dictionary from processor"
    )
    confidence: float = 1.0
    error_details: str | None = None
    execution_notes: list[str] = Field(default_factory=list)


class BaseDocumentProcessorAdapter(ABC):
    """Abstract interface that all document intelligence processor adapters must implement."""

    def __init__(self, metadata: ProcessorMetadata) -> None:
        self.metadata = metadata

    @abstractmethod
    def check_availability(self) -> bool:
        """Check whether the model weights, local runtime, or remote endpoint are ready."""
        ...

    def is_available(self) -> bool:
        """Convenience alias for check_availability()."""
        return self.check_availability()

    @abstractmethod
    def process_page(
        self,
        pdf_path: Path | str,
        page_number: int,
        page_width: float = 595.28,
        page_height: float = 841.89,
        image_path: Path | str | None = None,
        operations: Sequence[ProcessorOperation] | None = None,
        options: dict[str, Any] | None = None,
    ) -> ProcessorExecutionResult:
        """Execute inference on an individual document page and normalize into CDO structures."""
        ...

    def get_metadata(self) -> ProcessorMetadata:
        """Return the processor specification and capability profile."""
        return self.metadata

    def unload_model(self) -> None:
        """Unload weights from memory or GPU device to free unified RAM."""
        pass
