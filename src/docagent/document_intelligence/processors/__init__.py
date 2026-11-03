"""Document AI processor adapters, multi-processor reconciliation, and intelligent routing.

Exposes adapters for Chandra OCR 2, Surya, Marker, and native PDFium engines,
along with intelligent routing and ground-truth anchored reconciliation.
"""

from __future__ import annotations

from docagent.document_intelligence.processors.base import (
    BaseDocumentProcessorAdapter,
    ProcessorExecutionResult,
    ProcessorMetadata,
    ProcessorOperation,
    ProcessorStatus,
    ProcessorType,
)
from docagent.document_intelligence.processors.chandra_adapter import (
    ChandraOCR2Adapter,
)
from docagent.document_intelligence.processors.marker_adapter import (
    MarkerPipelineAdapter,
)
from docagent.document_intelligence.processors.reconciliation import (
    MultiProcessorReconciler,
    ReconciledPageResult,
    ReconciliationAuditEntry,
    SequenceElement,
)
from docagent.document_intelligence.processors.router import (
    IntelligentProcessorRouter,
    RoutingDecision,
)
from docagent.document_intelligence.processors.surya_adapter import (
    SuryaDocumentAIAdapter,
)

__all__ = [
    "BaseDocumentProcessorAdapter",
    "ChandraOCR2Adapter",
    "IntelligentProcessorRouter",
    "MarkerPipelineAdapter",
    "MultiProcessorReconciler",
    "ProcessorExecutionResult",
    "ProcessorMetadata",
    "ProcessorOperation",
    "ProcessorStatus",
    "ProcessorType",
    "ReconciledPageResult",
    "ReconciliationAuditEntry",
    "RoutingDecision",
    "SequenceElement",
    "SuryaDocumentAIAdapter",
]
