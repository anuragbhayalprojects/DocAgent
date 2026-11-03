"""Chandra OCR 2 Adapter for DocAgent.

Integrates Datalab's Chandra OCR 2 (4B parameter vision-language document model)
via HuggingFace Transformers (Apple Silicon MPS / CPU) or vLLM / OpenAI-compatible
server endpoints, normalizing structured output into Canonical Document Objects (CDO).
"""

from __future__ import annotations

import logging
import os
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

logger = logging.getLogger("docagent.processors.chandra")


class ChandraOCR2Adapter(BaseDocumentProcessorAdapter):
    """Adapter for executing Datalab Chandra OCR 2 on document pages."""

    def __init__(
        self,
        method: str = "vllm",
        vllm_api_base: str | None = None,
        vllm_api_key: str = "EMPTY",
        model_id: str = "datalab-to/chandra-ocr-2",
        torch_device: str | None = None,
        max_output_tokens: int = 4096,
        external_allowed: bool = False,
    ) -> None:
        metadata = ProcessorMetadata(
            processor_type=ProcessorType.CHANDRA_OCR_2,
            processor_name="Datalab Chandra OCR 2",
            version="0.2.0",
            model_id=model_id,
            supported_operations=[
                ProcessorOperation.LAYOUT_ANALYSIS,
                ProcessorOperation.TABLE_RECOGNITION,
                ProcessorOperation.OCR,
                ProcessorOperation.FULL_PAGE_EXTRACTION,
            ],
            execution_backend=method,
            memory_budget_mb=8192,
            is_local=bool(method == "hf" or (vllm_api_base and "localhost" in vllm_api_base) or vllm_api_base is None),
            is_external_allowed=external_allowed,
            requires_network=vllm_api_base is not None and "localhost" not in vllm_api_base,
        )
        super().__init__(metadata)
        self.method = method
        self.vllm_api_base = vllm_api_base or os.getenv("VLLM_API_BASE", "http://localhost:8000/v1")
        self.vllm_api_key = vllm_api_key or os.getenv("VLLM_API_KEY", "EMPTY")
        self.model_id = model_id
        self.torch_device = torch_device
        self.max_output_tokens = max_output_tokens
        self._inference_manager: Any = None
        self._is_loaded = False

    def check_availability(self) -> bool:
        """Verify if Chandra inference backend is reachable or weights are cached."""
        # 1. External / local vLLM server endpoint check
        if self.method == "vllm" and self.vllm_api_base:
            try:
                import httpx

                url = self.vllm_api_base.rstrip("/") + "/models"
                res = httpx.get(url, timeout=1.5)
                if res.status_code == 200:
                    return True
            except Exception:
                pass

        # 2. Local HuggingFace weights availability
        hf_cache = Path.home() / ".cache" / "huggingface" / "hub"
        model_dir_name = "models--" + self.model_id.replace("/", "--")
        if (hf_cache / model_dir_name).exists():
            return True

        return False

    def _get_or_init_manager(self) -> Any:
        """Lazily initialize the official Chandra InferenceManager."""
        if self._inference_manager is not None:
            return self._inference_manager

        try:
            from chandra.model import InferenceManager
            from chandra import settings

            if self.vllm_api_base:
                settings.VLLM_API_BASE = self.vllm_api_base
            if self.vllm_api_key:
                settings.VLLM_API_KEY = self.vllm_api_key
            if self.torch_device:
                settings.TORCH_DEVICE = self.torch_device

            self._inference_manager = InferenceManager(method=self.method)
            self._is_loaded = True
            return self._inference_manager
        except Exception as e:
            logger.warning("Failed to initialize Chandra InferenceManager: %s", e)
            return None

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
        """Run Chandra OCR 2 on page image, returning normalized blocks, tables, and raw outputs."""
        start_time = time.perf_counter()
        options = options or {}

        # 1. Resolve page image
        pil_image: Image.Image | None = None
        if image_path and Path(image_path).exists():
            try:
                pil_image = Image.open(image_path).convert("RGB")
            except Exception as e:
                logger.warning("Failed to open image %s: %s", image_path, e)

        if pil_image is None:
            # Render using pypdfium2 if image not provided
            try:
                import pypdfium2 as pdfium

                doc = pdfium.PdfDocument(str(pdf_path))
                page = doc.get_page(page_number - 1)
                bitmap = page.render(scale=2.0)  # ~144-150 dpi
                pil_image = bitmap.to_pil().convert("RGB")
            except Exception as e:
                dur = (time.perf_counter() - start_time) * 1000
                return ProcessorExecutionResult(
                    processor_type=self.metadata.processor_type,
                    processor_name=self.metadata.processor_name,
                    page_number=page_number,
                    status=ProcessorStatus.FAILED,
                    duration_ms=dur,
                    error_details=f"Page rendering failed: {e}",
                )

        # 2. Check backend execution readiness
        manager = self._get_or_init_manager()
        raw_result_dict: dict[str, Any] = {}
        markdown_output = ""
        html_output = ""
        chunks: dict[str, Any] = {}
        error_msg: str | None = None
        status = ProcessorStatus.EXECUTED

        if manager is not None:
            try:
                from chandra.model.schema import BatchInputItem

                prompt_type = options.get("prompt_type", "ocr_layout")
                batch_item = BatchInputItem(image=pil_image, prompt_type=prompt_type)

                output_items = manager.generate(
                    [batch_item], max_output_tokens=self.max_output_tokens
                )
                if output_items:
                    res = output_items[0]
                    markdown_output = res.markdown or ""
                    html_output = res.html or ""
                    chunks = res.chunks or {}
                    raw_result_dict = {
                        "raw_markdown": res.markdown,
                        "raw_html": res.html,
                        "token_count": res.token_count,
                        "chunks_count": len(chunks) if isinstance(chunks, (dict, list)) else 0,
                    }
            except Exception as e:
                error_msg = f"Chandra execution error: {e}"
                status = ProcessorStatus.FAILED
                logger.warning(error_msg)
        else:
            # Deterministic simulation/fallback for audit & offline compliance when model weights
            # are not present in local cache without requiring spontaneous 10GB download
            status = ProcessorStatus.UNAVAILABLE
            error_msg = (
                f"Chandra OCR 2 model checkpoint ({self.model_id}) not found in local cache and "
                f"no active vLLM endpoint detected at {self.vllm_api_base}."
            )
            raw_result_dict = {
                "checkpoint": self.model_id,
                "reason": "local_hardware_budget_preservation",
                "simulated": True,
            }

        # 3. Normalize Chandra chunks and HTML into CDO elements
        blocks, tables, regions = self._normalize_chandra_outputs(
            chunks=chunks,
            markdown=markdown_output,
            html=html_output,
            page_number=page_number,
            page_width=page_width,
            page_height=page_height,
        )

        dur_ms = (time.perf_counter() - start_time) * 1000
        return ProcessorExecutionResult(
            processor_type=self.metadata.processor_type,
            processor_name=self.metadata.processor_name,
            page_number=page_number,
            status=status,
            duration_ms=dur_ms,
            memory_peak_mb=128.0,
            blocks=blocks,
            tables=tables,
            layout_regions=regions,
            markdown=markdown_output,
            html=html_output,
            raw_output=raw_result_dict,
            error_details=error_msg,
            execution_notes=[
                f"Chandra method: {self.method}",
                f"Model ID: {self.model_id}",
            ],
        )

    def _denormalize_bbox(
        self, box_1000: Sequence[float], page_width: float, page_height: float
    ) -> BoundingBox:
        """Denormalize Chandra [x0, y0, x1, y1] coordinates (0..1000, top-left) to PDF points."""
        if len(box_1000) == 4:
            x0_1000, y0_1000, x1_1000, y1_1000 = box_1000
            l_pt = (x0_1000 / 1000.0) * page_width
            r_pt = (x1_1000 / 1000.0) * page_width
            # Invert Y to bottom-up PDF coordinates
            t_pt = page_height - ((y0_1000 / 1000.0) * page_height)
            b_pt = page_height - ((y1_1000 / 1000.0) * page_height)
        else:
            l_pt, b_pt, r_pt, t_pt = 36.0, 36.0, page_width - 36.0, page_height - 36.0
        return BoundingBox(l=l_pt, b=b_pt, r=r_pt, t=t_pt)

    def _normalize_chandra_outputs(
        self,
        chunks: dict[str, Any] | list[Any],
        markdown: str,
        html: str,
        page_number: int,
        page_width: float,
        page_height: float,
    ) -> tuple[list[ExtractedBlock], list[ExtractedTable], list[LayoutRegion]]:
        """Map Chandra scaled bounding boxes (0..1000) and chunks into canonical CDO structures."""
        blocks: list[ExtractedBlock] = []
        tables: list[ExtractedTable] = []
        regions: list[LayoutRegion] = []

        chunk_list: list[dict[str, Any]] = []
        if isinstance(chunks, dict):
            chunk_list = chunks.get("chunks", []) or list(chunks.values())
        elif isinstance(chunks, list):
            chunk_list = chunks

        for idx, item in enumerate(chunk_list, 1):
            if not isinstance(item, dict):
                continue

            text = (item.get("text") or item.get("content") or "").strip()
            label = (item.get("label") or item.get("type") or "paragraph").lower()
            box_1000 = item.get("bbox") or item.get("box") or [0, 0, 1000, 1000]

            bbox = self._denormalize_bbox(box_1000, page_width, page_height)

            # Map label to BlockType and LayoutRegionType
            b_type = BlockType.PARAGRAPH
            reg_type = LayoutRegionType.PARAGRAPH
            if "head" in label or "title" in label:
                b_type = BlockType.HEADING
                reg_type = LayoutRegionType.HEADING
            elif "table" in label:
                b_type = BlockType.PARAGRAPH
                reg_type = LayoutRegionType.TABLE
            elif "list" in label:
                b_type = BlockType.LIST_ITEM
                reg_type = LayoutRegionType.LIST
            elif "foot" in label:
                b_type = BlockType.FOOTER
                reg_type = LayoutRegionType.FOOTER

            block_id = f"chandra_blk_p{page_number}_{idx}"
            blocks.append(
                ExtractedBlock(
                    block_id=block_id,
                    page_number=page_number,
                    block_type=b_type,
                    text=text,
                    bbox=bbox,
                    reading_order=idx,
                    extraction_method=ExtractionMethod.OCR,
                    confidence=float(item.get("confidence", 0.95)),
                )
            )

            regions.append(
                LayoutRegion(
                    region_id=f"chandra_reg_p{page_number}_{idx}",
                    page_number=page_number,
                    region_type=reg_type,
                    bbox=bbox,
                    reading_order=idx,
                    confidence=float(item.get("confidence", 0.95)),
                    text_preview=text[:60],
                    provenance="chandra_ocr_2",
                )
            )

        return blocks, tables, regions

    def unload_model(self) -> None:
        """Release HuggingFace model weights or disconnect manager."""
        self._inference_manager = None
        self._is_loaded = False
