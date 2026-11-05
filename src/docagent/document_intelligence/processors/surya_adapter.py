"""Surya Document AI Processor Adapter for DocAgent.

Integrates Datalab's Surya OCR suite for layout analysis (LayoutPredictor),
table recognition & cell mapping (TableRecPredictor), and reading-order extraction.
"""

from __future__ import annotations

import logging
import os
import socket
import time
from pathlib import Path
from typing import Any, Sequence

from PIL import Image

from docagent.document_intelligence.canonical_document.models import BoundingBox
from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedTable,
    ExtractionMethod,
    TableCell,
)
from docagent.document_intelligence.layout.models import LayoutRegion, LayoutRegionType
from docagent.document_intelligence.processors.base import (
    BaseDocumentProcessorAdapter,
    ProcessorExecutionResult,
    ProcessorMetadata,
    ProcessorOperation,
    ProcessorStatus,
    ProcessorType,
)

logger = logging.getLogger("docagent.processors.surya")


class SuryaDocumentAIAdapter(BaseDocumentProcessorAdapter):
    """Adapter for running Surya layout analysis and table recognition."""

    def __init__(
        self,
        inference_backend: str | None = None,
        inference_url: str | None = None,
    ) -> None:
        metadata = ProcessorMetadata(
            processor_type=ProcessorType.SURYA_FULL,
            processor_name="Datalab Surya OCR Suite",
            version="0.23.0",
            model_id="datalab-to/surya",
            supported_operations=[
                ProcessorOperation.LAYOUT_ANALYSIS,
                ProcessorOperation.TABLE_RECOGNITION,
                ProcessorOperation.READING_ORDER,
            ],
            execution_backend=inference_backend or "llamacpp",
            memory_budget_mb=1536,
            is_local=True,
            is_external_allowed=False,
            requires_network=False,
        )
        super().__init__(metadata)
        self.inference_backend = inference_backend
        self.inference_url = inference_url or os.getenv("SURYA_INFERENCE_URL")

        if "LLAMA_CPP_BINARY" not in os.environ:
            for candidate in (
                "/opt/homebrew/Cellar/ollama/0.40.11/libexec/lib/ollama/llama-server",
                "/opt/homebrew/bin/llama-server",
                "/usr/local/bin/llama-server",
            ):
                if Path(candidate).exists():
                    os.environ["LLAMA_CPP_BINARY"] = candidate
                    break

        self._inference_manager: Any = None
        self._layout_predictor: Any = None
        self._table_predictor: Any = None

    @staticmethod
    def _is_loopback_accessible() -> bool:
        """Check if local loopback networking is permitted in this execution environment."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.05)
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
                s.listen(1)
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s2:
                    s2.settimeout(0.05)
                    s2.connect(("127.0.0.1", port))
            return True
        except Exception:
            return False

    def check_availability(self) -> bool:
        """Surya is available locally on Apple Silicon / CPU when local IPC/socket is permitted."""
        try:
            import surya.layout  # noqa: F401
            import surya.table_rec  # noqa: F401

            return self._is_loopback_accessible()
        except ImportError:
            return False

    def _get_layout_predictor(self) -> Any:
        """Lazily initialize Surya LayoutPredictor."""
        if self._layout_predictor is None:
            try:
                from surya.layout import LayoutPredictor
                from surya.settings import settings

                settings.SURYA_INFERENCE_STARTUP_TIMEOUT = float(
                    os.getenv("SURYA_INFERENCE_STARTUP_TIMEOUT", "5.0")
                )
                settings.SURYA_INFERENCE_TIMEOUT_SECONDS = float(
                    os.getenv("SURYA_INFERENCE_TIMEOUT_SECONDS", "15.0")
                )
                if self.inference_backend:
                    settings.SURYA_INFERENCE_BACKEND = self.inference_backend
                if self.inference_url:
                    settings.SURYA_INFERENCE_URL = self.inference_url

                self._layout_predictor = LayoutPredictor()
            except Exception as e:
                logger.warning("Could not initialize Surya LayoutPredictor: %s", e)
        return self._layout_predictor

    def _get_table_predictor(self) -> Any:
        """Lazily initialize Surya TableRecPredictor."""
        if self._table_predictor is None:
            try:
                from surya.table_rec import TableRecPredictor
                from surya.settings import settings

                settings.SURYA_INFERENCE_STARTUP_TIMEOUT = float(
                    os.getenv("SURYA_INFERENCE_STARTUP_TIMEOUT", "5.0")
                )
                settings.SURYA_INFERENCE_TIMEOUT_SECONDS = float(
                    os.getenv("SURYA_INFERENCE_TIMEOUT_SECONDS", "15.0")
                )
                if self.inference_backend:
                    settings.SURYA_INFERENCE_BACKEND = self.inference_backend
                if self.inference_url:
                    settings.SURYA_INFERENCE_URL = self.inference_url

                self._table_predictor = TableRecPredictor()
            except Exception as e:
                logger.warning("Could not initialize Surya TableRecPredictor: %s", e)
        return self._table_predictor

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
        """Run Surya layout detection and table recognition on page image."""
        start_time = time.perf_counter()
        operations = operations or [
            ProcessorOperation.LAYOUT_ANALYSIS,
            ProcessorOperation.TABLE_RECOGNITION,
        ]

        # 1. Resolve page image
        pil_image: Image.Image | None = None
        if image_path and Path(image_path).exists():
            try:
                pil_image = Image.open(image_path).convert("RGB")
            except Exception as e:
                logger.warning("Failed to open image %s: %s", image_path, e)

        if pil_image is None:
            try:
                import pypdfium2 as pdfium

                doc = pdfium.PdfDocument(str(pdf_path))
                page = doc.get_page(page_number - 1)
                bitmap = page.render(scale=2.0)
                pil_image = bitmap.to_pil().convert("RGB")
            except Exception as e:
                dur = (time.perf_counter() - start_time) * 1000
                return ProcessorExecutionResult(
                    processor_type=self.metadata.processor_type,
                    processor_name=self.metadata.processor_name,
                    page_number=page_number,
                    status=ProcessorStatus.FAILED,
                    duration_ms=dur,
                    error_details=f"Rendering failed: {e}",
                )

        layout_regions: list[LayoutRegion] = []
        tables: list[ExtractedTable] = []
        blocks: list[ExtractedBlock] = []
        raw_output: dict[str, Any] = {}
        error_details: str | None = None
        status = ProcessorStatus.EXECUTED

        # 2. Run Layout Analysis if requested
        if ProcessorOperation.LAYOUT_ANALYSIS in operations:
            layout_predictor = self._get_layout_predictor()
            if layout_predictor is not None:
                try:
                    preds = layout_predictor([pil_image])
                    if preds and hasattr(preds[0], "bboxes"):
                        raw_boxes = preds[0].bboxes
                        raw_output["surya_layout_boxes"] = [b.model_dump() for b in raw_boxes]

                        img_w, img_h = pil_image.size
                        scale_x = page_width / float(img_w)
                        scale_y = page_height / float(img_h)

                        for idx, box in enumerate(raw_boxes, 1):
                            lbl = (box.label or "text").lower()
                            # box.polygon format: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
                            poly = getattr(box, "polygon", [])
                            if poly and len(poly) >= 4:
                                xs = [p[0] for p in poly]
                                ys = [p[1] for p in poly]
                                l_pt = min(xs) * scale_x
                                r_pt = max(xs) * scale_x
                                t_pt = page_height - (min(ys) * scale_y)
                                b_pt = page_height - (max(ys) * scale_y)
                            else:
                                l_pt, b_pt, r_pt, t_pt = 36.0, 36.0, page_width - 36.0, page_height - 36.0

                            bbox = BoundingBox(l=l_pt, b=b_pt, r=r_pt, t=t_pt)
                            reg_type = LayoutRegionType.PARAGRAPH
                            b_type = BlockType.PARAGRAPH
                            if "table" in lbl:
                                reg_type = LayoutRegionType.TABLE
                            elif "title" in lbl or "head" in lbl:
                                reg_type = LayoutRegionType.HEADING
                                b_type = BlockType.HEADING
                            elif "header" in lbl:
                                reg_type = LayoutRegionType.HEADER
                                b_type = BlockType.HEADER
                            elif "footer" in lbl:
                                reg_type = LayoutRegionType.FOOTER
                                b_type = BlockType.FOOTER
                            elif "figure" in lbl or "picture" in lbl:
                                reg_type = LayoutRegionType.FIGURE
                            elif "list" in lbl:
                                reg_type = LayoutRegionType.LIST
                                b_type = BlockType.LIST_ITEM

                            layout_regions.append(
                                LayoutRegion(
                                    region_id=f"surya_reg_p{page_number}_{idx}",
                                    page_number=page_number,
                                    region_type=reg_type,
                                    bbox=bbox,
                                    reading_order=idx,
                                    confidence=float(getattr(box, "confidence", 0.90)),
                                    text_preview=f"[{lbl}]",
                                    provenance="surya_layout",
                                )
                            )
                except Exception as e:
                    logger.warning("Surya layout execution error: %s", e)
                    error_details = str(e)
                    status = ProcessorStatus.FAILED

        # 3. Run Table Recognition if requested
        if ProcessorOperation.TABLE_RECOGNITION in operations:
            table_predictor = self._get_table_predictor()
            if table_predictor is not None:
                try:
                    tbl_preds = table_predictor([pil_image])
                    if tbl_preds:
                        for t_idx, t_res in enumerate(tbl_preds, 1):
                            raw_output[f"surya_table_{t_idx}"] = (
                                t_res.model_dump() if hasattr(t_res, "model_dump") else str(t_res)
                            )
                            # Extract reconstructed cells
                            cells_data = getattr(t_res, "cells", [])
                            cells_list: list[TableCell] = []
                            for c in cells_data:
                                poly = getattr(c, "polygon", [])
                                c_l, c_b, c_r, c_t = 0.0, 0.0, 0.0, 0.0
                                if poly and len(poly) >= 4:
                                    img_w, img_h = pil_image.size
                                    scale_x = page_width / float(img_w)
                                    scale_y = page_height / float(img_h)
                                    c_l = min(p[0] for p in poly) * scale_x
                                    c_r = max(p[0] for p in poly) * scale_x
                                    c_t = page_height - (min(p[1] for p in poly) * scale_y)
                                    c_b = page_height - (max(p[1] for p in poly) * scale_y)

                                cells_list.append(
                                    TableCell(
                                        cell_id=f"cell_{t_idx}_{getattr(c, 'row_id', 0)}_{getattr(c, 'col_id', 0)}",
                                        row_index=int(getattr(c, "row_id", 0)),
                                        col_index=int(getattr(c, "col_id", 0)),
                                        row_span=1,
                                        col_span=1,
                                        text=str(getattr(c, "text", "")),
                                        bbox=BoundingBox(l=c_l, b=c_b, r=c_r, t=c_t),
                                        is_header=int(getattr(c, "row_id", 0)) == 0,
                                    )
                                )

                            num_rows = len(getattr(t_res, "rows", [])) or (
                                max((c.row_index for c in cells_list), default=-1) + 1
                            )
                            num_cols = len(getattr(t_res, "cols", [])) or (
                                max((c.col_index for c in cells_list), default=-1) + 1
                            )

                            if num_rows > 0 and num_cols > 0:
                                tables.append(
                                    ExtractedTable(
                                        table_id=f"surya_tbl_p{page_number}_{t_idx}",
                                        page_number=page_number,
                                        bbox=BoundingBox(
                                            l=36.0,
                                            b=36.0,
                                            r=page_width - 36.0,
                                            t=page_height - 36.0,
                                        ),
                                        row_count=num_rows,
                                        col_count=num_cols,
                                        cells=cells_list,
                                        html=getattr(t_res, "html", ""),
                                        headers=[],
                                        rows=[],
                                    )
                                )
                except Exception as e:
                    logger.warning("Surya table recognition execution error: %s", e)
                    if error_details:
                        error_details += f"; TableRec: {e}"
                    else:
                        error_details = f"TableRec: {e}"

        dur_ms = (time.perf_counter() - start_time) * 1000
        return ProcessorExecutionResult(
            processor_type=self.metadata.processor_type,
            processor_name=self.metadata.processor_name,
            page_number=page_number,
            status=status,
            duration_ms=dur_ms,
            memory_peak_mb=350.0,
            blocks=blocks,
            tables=tables,
            layout_regions=layout_regions,
            raw_output=raw_output,
            error_details=error_details,
            execution_notes=[
                f"Surya operations executed: {[op.value for op in operations]}",
                f"Layout regions detected: {len(layout_regions)}",
                f"Tables detected: {len(tables)}",
            ],
        )

    def unload_model(self) -> None:
        """Release Surya predictor instances."""
        self._layout_predictor = None
        self._table_predictor = None
        if self._inference_manager is not None:
            try:
                self._inference_manager.stop()
            except Exception:
                pass
            self._inference_manager = None
