"""Document extraction domain models, service, and artifacts for DocAgent."""

from docagent.document_intelligence.extraction.models import (
    BlockType,
    BoundingBox,
    DocumentExtractionResult,
    ExtractedBlock,
    ExtractedFigure,
    ExtractedPage,
    ExtractedSpan,
    ExtractedTable,
    ExtractionMethod,
    ExtractionStatus,
    FigureType,
    TableCell,
)

__all__ = [
    "BlockType",
    "BoundingBox",
    "DocumentExtractionResult",
    "DocumentExtractionService",
    "ExtractedBlock",
    "ExtractedFigure",
    "ExtractedPage",
    "ExtractedSpan",
    "ExtractedTable",
    "ExtractionMethod",
    "ExtractionStatus",
    "FigureType",
    "TableCell",
]


def __getattr__(name: str) -> object:
    if name == "DocumentExtractionService":
        from docagent.document_intelligence.extraction.service import DocumentExtractionService

        return DocumentExtractionService
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
