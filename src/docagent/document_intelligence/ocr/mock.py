"""Deterministic Mock OCR Adapter for Unit Testing."""

from pathlib import Path

from docagent.document_intelligence.extraction.models import BoundingBox
from docagent.document_intelligence.ocr.base import (
    BaseOCRAdapter,
    OCRBlock,
    OCRLine,
    OCROutput,
    OCRWord,
)


class MockOCRAdapter(BaseOCRAdapter):
    """Predictable mock OCR adapter returning pre-configured text and confidence."""

    def __init__(
        self,
        canned_text: str = "Mock OCR Text Line",
        canned_confidence: float = 95.0,
        available: bool = True,
    ) -> None:
        self.canned_text = canned_text
        self.canned_confidence = canned_confidence
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def ocr_image(
        self,
        image_path: Path | str,
        language: str = "eng",
        page_width_pts: float | None = None,
        page_height_pts: float | None = None,
        image_dpi: int = 150,
        **kwargs: object,
    ) -> OCROutput:
        width = page_width_pts or 612.0
        height = page_height_pts or 792.0

        words = []
        for idx, token in enumerate(self.canned_text.split()):
            w_bbox = BoundingBox(
                l=50.0 + (idx * 40.0),
                b=height - 100.0,
                r=50.0 + ((idx + 1) * 40.0),
                t=height - 85.0,
                page_width=width,
                page_height=height,
            )
            words.append(
                OCRWord(
                    word_id=f"mw_{idx + 1}",
                    text=token,
                    bbox=w_bbox,
                    confidence=self.canned_confidence,
                )
            )

        bbox = BoundingBox(
            l=50.0,
            b=height - 100.0,
            r=width - 50.0,
            t=height - 85.0,
            page_width=width,
            page_height=height,
        )
        line = OCRLine(line_id="mline_1", text=self.canned_text, bbox=bbox, words=words)
        block = OCRBlock(
            block_id="mblock_1",
            text=self.canned_text,
            bbox=bbox,
            lines=[line],
            confidence=self.canned_confidence,
        )

        return OCROutput(
            text=self.canned_text,
            blocks=[block],
            engine_name="mock_ocr",
            engine_version="1.0.0",
            language=language,
            confidence=self.canned_confidence,
            metadata={"mock": True},
        )
