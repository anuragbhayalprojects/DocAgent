"""OCR engine adapters and routing for DocAgent document intelligence."""

from docagent.document_intelligence.ocr.base import (
    BaseOCRAdapter,
    OCRBlock,
    OCRLine,
    OCROutput,
    OCRWord,
)
from docagent.document_intelligence.ocr.mock import MockOCRAdapter
from docagent.document_intelligence.ocr.router import OCRRouter
from docagent.document_intelligence.ocr.tesseract import TesseractOCRAdapter

__all__ = [
    "BaseOCRAdapter",
    "MockOCRAdapter",
    "OCRBlock",
    "OCRLine",
    "OCROutput",
    "OCRRouter",
    "OCRWord",
    "TesseractOCRAdapter",
]
