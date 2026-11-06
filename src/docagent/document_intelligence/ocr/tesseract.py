"""Tesseract OCR Adapter for DocAgent (Phase 2B).

Invokes the local tesseract executable with TSV output, extracting words, lines,
blocks, genuine confidence scores, and converting pixel coordinates to PDF point coordinates.
"""

from __future__ import annotations

import csv
import io
import logging
import os
import shutil
import subprocess
import uuid
from pathlib import Path

import yaml

from docagent.document_intelligence.extraction.models import BoundingBox
from docagent.document_intelligence.ocr.base import (
    BaseOCRAdapter,
    OCRBlock,
    OCRLine,
    OCROutput,
    OCRWord,
)

logger = logging.getLogger(__name__)


class TesseractOCRAdapter(BaseOCRAdapter):
    """Local CLI adapter for Tesseract OCR."""

    def __init__(
        self, tesseract_cmd: str | None = None, timeout_seconds: float = 60.0
    ) -> None:
        self.tesseract_cmd = (
            tesseract_cmd
            or os.environ.get("DOCAGENT_TESSERACT_PATH")
            or shutil.which("tesseract")
            or "/opt/homebrew/bin/tesseract"
        )
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_yaml(
        cls, path: Path | str = "config/document_processing/processors.yaml"
    ) -> TesseractOCRAdapter:
        """Instantiate TesseractOCRAdapter with parameters from central configuration."""
        p = Path(path)
        if not p.exists():
            return cls()
        with open(p, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        tess_cfg = data.get("processors", {}).get("tesseract", {})
        timeout = float(tess_cfg.get("timeout_seconds", 60.0))
        return cls(timeout_seconds=timeout)

    def is_available(self) -> bool:
        """Check if tesseract binary exists and can be executed."""
        if not self.tesseract_cmd:
            return False
        cmd_path = Path(self.tesseract_cmd)
        if cmd_path.exists() and os.access(cmd_path, os.X_OK):
            return True
        return shutil.which(self.tesseract_cmd) is not None

    def ocr_image(
        self,
        image_path: Path | str,
        language: str = "eng",
        page_width_pts: float | None = None,
        page_height_pts: float | None = None,
        image_dpi: int = 150,
        **kwargs: object,
    ) -> OCROutput:
        """Execute tesseract on image file and parse tab-separated output."""
        img_p = Path(image_path)
        if not img_p.exists():
            raise FileNotFoundError(f"Image file not found for OCR: {img_p}")

        if not self.is_available():
            raise RuntimeError(f"Tesseract executable '{self.tesseract_cmd}' is not available.")

        # Command: tesseract <image> stdout tsv -l <language>
        cmd = [self.tesseract_cmd, str(img_p), "stdout", "tsv", "-l", language]
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                check=True,
                text=True,
                timeout=self.timeout_seconds,
            )
            tsv_text = res.stdout
        except subprocess.CalledProcessError as e:
            logger.error("Tesseract execution failed: %s (stderr: %s)", e, e.stderr)
            raise RuntimeError(f"Tesseract failed with exit code {e.returncode}: {e.stderr}") from e
        except subprocess.TimeoutExpired as e:
            raise TimeoutError(f"Tesseract OCR execution timed out after {self.timeout_seconds} seconds") from e

        return self._parse_tsv(
            tsv_text=tsv_text,
            language=language,
            page_width_pts=page_width_pts,
            page_height_pts=page_height_pts,
            image_dpi=image_dpi,
        )

    def _parse_tsv(
        self,
        tsv_text: str,
        language: str,
        page_width_pts: float | None = None,
        page_height_pts: float | None = None,
        image_dpi: int = 150,
    ) -> OCROutput:
        """Parse Tesseract TSV output into OCRBlock, OCRLine, OCRWord hierarchy."""
        scale = 72.0 / image_dpi if image_dpi > 0 else 1.0

        reader = csv.reader(io.StringIO(tsv_text), delimiter="\t")
        try:
            next(reader)
        except StopIteration:
            return OCROutput(
                text="",
                blocks=[],
                engine_name="tesseract",
                engine_version="5.x",
                language=language,
                confidence=None,
            )

        # Expected indices:
        # level: 0, block_num: 2, par_num: 3, line_num: 4, word_num: 5,
        # left: 6, top: 7, width: 8, height: 9, conf: 10, text: 11
        blocks_map: dict[int, list[OCRWord]] = {}
        all_words: list[OCRWord] = []
        confidences: list[float] = []

        for row in reader:
            if len(row) < 12:
                continue
            level = row[0]
            if level != "5":  # 5 indicates a word
                continue

            word_text = row[11].strip()
            conf_str = row[10]
            try:
                conf = float(conf_str)
            except ValueError:
                conf = -1.0

            if conf < 0.0 or not word_text:
                continue

            px_l = float(row[6])
            px_t = float(row[7])
            px_w = float(row[8])
            px_h = float(row[9])

            # Convert to PDF bottom-left coordinate space if page dimensions given
            if page_height_pts is not None:
                box_l = px_l * scale
                box_r = (px_l + px_w) * scale
                box_t = page_height_pts - (px_t * scale)
                box_b = page_height_pts - ((px_t + px_h) * scale)
            else:
                box_l = px_l * scale
                box_b = px_t * scale
                box_r = (px_l + px_w) * scale
                box_t = (px_t + px_h) * scale

            bbox = BoundingBox(
                l=box_l,
                b=box_b,
                r=box_r,
                t=box_t,
                page_width=page_width_pts,
                page_height=page_height_pts,
            )
            word = OCRWord(
                word_id=f"w_{uuid.uuid4().hex[:6]}",
                text=word_text,
                bbox=bbox,
                confidence=conf,
            )

            block_num = int(row[2])
            if block_num not in blocks_map:
                blocks_map[block_num] = []
            blocks_map[block_num].append(word)
            all_words.append(word)
            confidences.append(conf)

        ocr_blocks: list[OCRBlock] = []
        for b_num, words in sorted(blocks_map.items()):
            if not words:
                continue
            b_l = min(w.bbox.l for w in words)
            b_b = min(w.bbox.b for w in words)
            b_r = max(w.bbox.r for w in words)
            b_t = max(w.bbox.t for w in words)
            b_text = " ".join(w.text for w in words)
            b_conf = sum(w.confidence for w in words) / len(words)

            block_bbox = BoundingBox(
                l=b_l, b=b_b, r=b_r, t=b_t, page_width=page_width_pts, page_height=page_height_pts
            )
            line = OCRLine(
                line_id=f"line_{uuid.uuid4().hex[:6]}",
                text=b_text,
                bbox=block_bbox,
                words=words,
            )
            ocr_blocks.append(
                OCRBlock(
                    block_id=f"ocr_blk_{b_num}",
                    text=b_text,
                    bbox=block_bbox,
                    lines=[line],
                    confidence=b_conf,
                )
            )

        mean_conf = (sum(confidences) / len(confidences)) if confidences else None
        full_text = "\n\n".join(b.text for b in ocr_blocks)

        return OCROutput(
            text=full_text,
            blocks=ocr_blocks,
            engine_name="tesseract",
            engine_version="5.5.3",
            language=language,
            confidence=mean_conf,
            metadata={"word_count": len(all_words)},
        )
