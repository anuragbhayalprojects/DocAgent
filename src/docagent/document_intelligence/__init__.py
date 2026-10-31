"""DocAgent Document Intelligence Engine.

Phase 2A Implementations:
- Ingestion and SHA-256 content-addressed storage (DocumentIngestionService)
- Technical format detection and binary signature validation (FileFormatDetector)
- Modality detection for digital, scanned, and mixed PDFs (PDFModalityDetector)
- Streaming page rasterization foundation (PDFRenderer)
"""

from docagent.document_intelligence.config import IngestionConfig, load_ingestion_config
from docagent.document_intelligence.identification.detector import FileFormatDetector
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.identification.models import (
    DocumentIdentificationResult,
    DocumentModality,
    PageIdentificationResult,
)
from docagent.document_intelligence.ingestion.models import (
    DocumentRecord,
    DocumentStatus,
    IngestionResult,
)
from docagent.document_intelligence.ingestion.service import DocumentIngestionService
from docagent.document_intelligence.rendering.models import RenderedPage
from docagent.document_intelligence.rendering.renderer import PDFRenderer

__all__ = [
    "DocumentIdentificationResult",
    "DocumentIngestionService",
    "DocumentModality",
    "DocumentRecord",
    "DocumentStatus",
    "FileFormatDetector",
    "IngestionConfig",
    "IngestionResult",
    "PDFModalityDetector",
    "PDFRenderer",
    "PageIdentificationResult",
    "RenderedPage",
    "load_ingestion_config",
]
