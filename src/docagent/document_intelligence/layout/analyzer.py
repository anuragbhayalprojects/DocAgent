"""Layout analysis and structural primitive classification for DocAgent (Phase 2B).

Provides deterministic rule-based layout analysis including:
- Multi-column reading order detection
- Block type classification (heading, paragraph, header, footer, caption, list_item)
- Cross-page repeated header and footer detection
- Chart candidate detection without data hallucination
"""

import re
from collections.abc import Sequence

from docagent.document_intelligence.extraction.models import (
    BlockType,
    ExtractedBlock,
    ExtractedFigure,
    ExtractedPage,
    FigureType,
)

_LIST_ITEM_REGEX = re.compile(
    r"^(?:[-*•\u2022\u25e6\u2013\u2014]|\(?\d{1,3}[\.\)]|\(?[a-zA-Z][\.\)]|\(?[ivxIVX]{1,5}\))\s+"
)
_CAPTION_REGEX = re.compile(
    r"^(?:Figure|Fig\.|Table|Tab\.|Chart|Graph|Diagram|Plate)\s+\d+[:\.]?\s*",
    re.IGNORECASE,
)
_CHART_KEYWORD_REGEX = re.compile(
    r"\b(?:chart|graph|plot|histogram|trend|diagram|bar\s+chart|pie\s+chart|line\s+chart)\b",
    re.IGNORECASE,
)
_PAGE_NUM_REGEX = re.compile(
    r"^(?:page\s+)?(?:\d{1,4}\s*(?:of|/)\s*\d{1,4}|\d{1,4})$",
    re.IGNORECASE,
)


class LayoutAnalyzer:
    """Analyzes layout structures, reading order, and block semantics."""

    def __init__(
        self,
        header_margin_pct: float = 0.10,
        footer_margin_pct: float = 0.10,
        heading_font_ratio: float = 1.15,
        multi_column_gutter_pts: float = 15.0,
    ) -> None:
        """Initialize layout analyzer with geometric and statistical thresholds.

        Args:
            header_margin_pct: Fraction of page height from top treated as header zone.
            footer_margin_pct: Fraction of page height from bottom treated as footer zone.
            heading_font_ratio: Font size multiplier above median body font to treat as heading.
            multi_column_gutter_pts: Minimum horizontal gap between columns.
        """
        self.header_margin_pct = header_margin_pct
        self.footer_margin_pct = footer_margin_pct
        self.heading_font_ratio = heading_font_ratio
        self.multi_column_gutter_pts = multi_column_gutter_pts

    def analyze_document(self, pages: Sequence[ExtractedPage]) -> list[ExtractedPage]:
        """Perform document-wide layout analysis including cross-page header/footer detection.

        Args:
            pages: List of extracted pages in the document.

        Returns:
            List of enhanced ExtractedPage instances with refined layout semantics.
        """
        if not pages:
            return []

        # Step 1: Detect cross-page repeated headers and footers
        repeated_headers, repeated_footers = self.detect_repeated_headers_footers(pages)

        analyzed_pages: list[ExtractedPage] = []
        for page in pages:
            analyzed = self.analyze_page(
                page,
                known_repeated_headers=repeated_headers,
                known_repeated_footers=repeated_footers,
            )
            analyzed_pages.append(analyzed)

        return analyzed_pages

    def analyze_page(
        self,
        page: ExtractedPage,
        known_repeated_headers: set[str] | None = None,
        known_repeated_footers: set[str] | None = None,
    ) -> ExtractedPage:
        """Analyze layout and classify blocks on a single page.

        Args:
            page: Input page with raw blocks.
            known_repeated_headers: Optional set of normalized strings confirmed as headers.
            known_repeated_footers: Optional set of normalized strings confirmed as footers.

        Returns:
            Enhanced ExtractedPage with classified blocks and reading order.
        """
        known_headers = known_repeated_headers or set()
        known_footers = known_repeated_footers or set()

        # Compute median body font size for heading heuristic
        font_sizes: list[float] = []
        for block in page.blocks:
            for span in block.spans:
                if span.font_size and span.font_size > 0:
                    font_sizes.append(span.font_size)
        median_font_size = 10.0
        if font_sizes:
            font_sizes.sort()
            median_font_size = font_sizes[len(font_sizes) // 2]

        # Classify each block
        updated_blocks: list[ExtractedBlock] = []
        header_candidates: list[str] = list(page.header_candidates)
        footer_candidates: list[str] = list(page.footer_candidates)

        for block in page.blocks:
            classified_type = self._classify_block(
                block=block,
                page_height=page.height_pts,
                median_font_size=median_font_size,
                known_headers=known_headers,
                known_footers=known_footers,
            )

            if classified_type == BlockType.HEADER:
                normalized = self._normalize_for_comparison(block.text)
                if normalized and normalized not in header_candidates:
                    header_candidates.append(normalized)
            elif classified_type == BlockType.FOOTER:
                normalized = self._normalize_for_comparison(block.text)
                if normalized and normalized not in footer_candidates:
                    footer_candidates.append(normalized)

            if classified_type != block.block_type:
                # Update block type while keeping immutable model intact
                new_block = ExtractedBlock(
                    block_id=block.block_id,
                    page_number=block.page_number,
                    block_type=classified_type,
                    text=block.text,
                    bbox=block.bbox,
                    reading_order=block.reading_order,
                    extraction_method=block.extraction_method,
                    confidence=block.confidence,
                    spans=block.spans,
                    evidence_ref=block.evidence_ref,
                )
                updated_blocks.append(new_block)
            else:
                updated_blocks.append(block)

        # Detect reading order (multi-column aware)
        ordered_blocks = self.detect_reading_order(
            blocks=updated_blocks,
            page_width=page.width_pts,
            page_height=page.height_pts,
        )

        # Detect chart candidates among figures
        updated_figures = self.detect_chart_candidates(page.figures, ordered_blocks)

        return ExtractedPage(
            page_number=page.page_number,
            width_pts=page.width_pts,
            height_pts=page.height_pts,
            rotation=page.rotation,
            modality=page.modality,
            extraction_method=page.extraction_method,
            engine_name=page.engine_name,
            engine_version=page.engine_version,
            blocks=ordered_blocks,
            tables=page.tables,
            figures=updated_figures,
            header_candidates=header_candidates,
            footer_candidates=footer_candidates,
            duration_ms=page.duration_ms,
            warnings=page.warnings,
            errors=page.errors,
        )

    def detect_reading_order(
        self,
        blocks: Sequence[ExtractedBlock],
        page_width: float,
        page_height: float,
    ) -> list[ExtractedBlock]:
        """Order blocks according to natural multi-column reading flow.

        Detects if content is organized in multiple columns (e.g. 2 columns).
        Sorts column-by-column top-to-bottom, or single column top-to-bottom.
        Assigns sequential reading_order indices.
        """
        if not blocks:
            return []

        # Separate headers and footers first: headers go first, footers last
        header_blocks = [b for b in blocks if b.block_type == BlockType.HEADER]
        footer_blocks = [b for b in blocks if b.block_type == BlockType.FOOTER]
        body_blocks = [
            b for b in blocks if b.block_type not in (BlockType.HEADER, BlockType.FOOTER)
        ]

        # Check for multi-column layout in body blocks
        columns = self._partition_into_columns(body_blocks, page_width)

        ordered_body: list[ExtractedBlock] = []
        for col_blocks in columns:
            # Within a column, sort top-to-bottom (higher bbox.b is higher in PDF points)
            # For blocks at almost the same vertical level, sort left-to-right (lower bbox.l)
            sorted_col = sorted(
                col_blocks,
                key=lambda b: (-round(b.bbox.b / 4.0) * 4.0, b.bbox.l),
            )
            ordered_body.extend(sorted_col)

        # Sort headers top-to-bottom
        sorted_headers = sorted(header_blocks, key=lambda b: (-b.bbox.b, b.bbox.l))
        # Sort footers top-to-bottom
        sorted_footers = sorted(footer_blocks, key=lambda b: (-b.bbox.b, b.bbox.l))

        all_ordered = sorted_headers + ordered_body + sorted_footers

        # Re-index reading order
        reindexed: list[ExtractedBlock] = []
        for idx, block in enumerate(all_ordered):
            if block.reading_order != idx:
                reindexed.append(
                    ExtractedBlock(
                        block_id=block.block_id,
                        page_number=block.page_number,
                        block_type=block.block_type,
                        text=block.text,
                        bbox=block.bbox,
                        reading_order=idx,
                        extraction_method=block.extraction_method,
                        confidence=block.confidence,
                        spans=block.spans,
                        evidence_ref=block.evidence_ref,
                    )
                )
            else:
                reindexed.append(block)

        return reindexed

    def detect_repeated_headers_footers(
        self,
        pages: Sequence[ExtractedPage],
    ) -> tuple[set[str], set[str]]:
        """Identify text snippets that appear consistently in header or footer zones across pages.

        Returns:
            Tuple of (repeated_header_strings, repeated_footer_strings).
        """
        if len(pages) < 2:
            return set(), set()

        header_counts: dict[str, int] = {}
        footer_counts: dict[str, int] = {}

        for page in pages:
            h_zone = page.height_pts * (1.0 - self.header_margin_pct)
            f_zone = page.height_pts * self.footer_margin_pct

            page_header_candidates: set[str] = set()
            page_footer_candidates: set[str] = set()

            for block in page.blocks:
                norm = self._normalize_for_comparison(block.text)
                if not norm or len(norm) < 3:
                    continue

                if block.bbox.b >= h_zone:
                    page_header_candidates.add(norm)
                elif block.bbox.t <= f_zone:
                    page_footer_candidates.add(norm)

            for cand in page_header_candidates:
                header_counts[cand] = header_counts.get(cand, 0) + 1
            for cand in page_footer_candidates:
                footer_counts[cand] = footer_counts.get(cand, 0) + 1

        # Threshold: present on at least 2 pages and >= 40% of multi-page documents
        min_occurrences = max(2, int(len(pages) * 0.4))
        repeated_headers = {
            text for text, count in header_counts.items() if count >= min_occurrences
        }
        repeated_footers = {
            text for text, count in footer_counts.items() if count >= min_occurrences
        }

        return repeated_headers, repeated_footers

    def detect_chart_candidates(
        self,
        figures: Sequence[ExtractedFigure],
        blocks: Sequence[ExtractedBlock],
    ) -> list[ExtractedFigure]:
        """Classify figures as charts if captions or nearby text indicate chart content.

        Avoids hallucinating data: merely updates figure_type without altering coordinates.
        """
        updated_figures: list[ExtractedFigure] = []

        # Find caption blocks
        caption_texts = [
            b.text
            for b in blocks
            if b.block_type == BlockType.CAPTION or _CAPTION_REGEX.search(b.text)
        ]

        for fig in figures:
            fig_type = fig.figure_type
            caption = fig.caption or ""

            # Check caption on figure
            if caption and _CHART_KEYWORD_REGEX.search(caption):
                fig_type = FigureType.CHART
            elif not caption:
                # Check if any nearby block or general page caption mentions chart keywords
                for cap_text in caption_texts:
                    if _CHART_KEYWORD_REGEX.search(cap_text):
                        fig_type = FigureType.CHART
                        if not caption:
                            caption = cap_text.strip()
                        break

            if fig_type != fig.figure_type or caption != fig.caption:
                updated_figures.append(
                    ExtractedFigure(
                        figure_id=fig.figure_id,
                        page_number=fig.page_number,
                        figure_type=fig_type,
                        bbox=fig.bbox,
                        caption=caption or fig.caption,
                        artifact_path=fig.artifact_path,
                        content_hash=fig.content_hash,
                        image_format=fig.image_format,
                        width_px=fig.width_px,
                        height_px=fig.height_px,
                        is_embedded_image=fig.is_embedded_image,
                        extraction_method=fig.extraction_method,
                        confidence=fig.confidence,
                    )
                )
            else:
                updated_figures.append(fig)

        return updated_figures

    def _classify_block(
        self,
        block: ExtractedBlock,
        page_height: float,
        median_font_size: float,
        known_headers: set[str],
        known_footers: set[str],
    ) -> BlockType:
        """Heuristic rule-based block classification."""
        # If already classified as table or figure region, keep it
        if block.block_type in (BlockType.TABLE_REGION, BlockType.FIGURE_REGION):
            return block.block_type

        text = block.text.strip()
        if not text:
            return BlockType.OTHER

        norm_text = self._normalize_for_comparison(text)

        # 1. Header detection
        top_zone = page_height * (1.0 - self.header_margin_pct)
        if norm_text in known_headers or (block.bbox.b >= top_zone and len(text) < 150):
            return BlockType.HEADER

        # 2. Footer detection
        bottom_zone = page_height * self.footer_margin_pct
        if norm_text in known_footers or _PAGE_NUM_REGEX.match(text):
            return BlockType.FOOTER
        if block.bbox.t <= bottom_zone and len(text) < 150:
            return BlockType.FOOTER

        # 3. Caption detection
        if _CAPTION_REGEX.search(text):
            return BlockType.CAPTION

        # 4. List item detection
        if _LIST_ITEM_REGEX.search(text):
            return BlockType.LIST_ITEM

        # 5. Heading detection
        # Check max font size in block
        max_font = 0.0
        is_bold = False
        for span in block.spans:
            if span.font_size and span.font_size > max_font:
                max_font = span.font_size
            if span.is_bold:
                is_bold = True

        is_heading_size = max_font >= (median_font_size * self.heading_font_ratio)
        is_short_line = len(text) < 120 and "\n" not in text

        # Match section numbered headings (e.g., "1. Introduction", "2.1 Background")
        has_heading_pattern = bool(
            re.match(r"^(?:Section\s+)?(?:\d{1,2}\.){1,3}\d{0,2}\s+[A-Z]", text)
        )

        if (
            (is_heading_size and is_short_line)
            or (is_bold and is_short_line)
            or has_heading_pattern
        ):
            return BlockType.HEADING

        return BlockType.PARAGRAPH

    def _partition_into_columns(
        self,
        blocks: Sequence[ExtractedBlock],
        page_width: float,
    ) -> list[list[ExtractedBlock]]:
        """Partition blocks into columns if a 2-column or 3-column layout is detected."""
        if len(blocks) < 4:
            return [list(blocks)]

        # Check if blocks cluster into distinct horizontal columns
        # Calculate midpoints of block bounding boxes
        midpoint = page_width / 2.0
        left_blocks: list[ExtractedBlock] = []
        right_blocks: list[ExtractedBlock] = []
        spanning_blocks: list[ExtractedBlock] = []

        for b in blocks:
            # Spans across midpoint with significant width
            if (
                b.bbox.l < midpoint - self.multi_column_gutter_pts
                and b.bbox.r > midpoint + self.multi_column_gutter_pts
            ):
                spanning_blocks.append(b)
            elif b.bbox.r <= midpoint + self.multi_column_gutter_pts:
                left_blocks.append(b)
            elif b.bbox.l >= midpoint - self.multi_column_gutter_pts:
                right_blocks.append(b)
            else:
                spanning_blocks.append(b)

        # If both left and right columns have significant representation (>= 2 blocks each)
        # and not dominated by spanning blocks
        if (
            len(left_blocks) >= 2
            and len(right_blocks) >= 2
            and len(spanning_blocks) <= (len(blocks) * 0.3)
        ):
            # Sort spanning blocks by top position, and split reading flow
            # For simplicity and standard reading order: Column 1, then Column 2
            # Spanning blocks are ordered by vertical position alongside the columns
            # If there are no spanning blocks:
            if not spanning_blocks:
                return [left_blocks, right_blocks]

            # If there are spanning blocks (e.g., title across top), integrate them:
            all_cols: list[list[ExtractedBlock]] = []
            # Split spanning blocks above vs below columns
            top_spanning = [
                b
                for b in spanning_blocks
                if b.bbox.b >= max((x.bbox.b for x in left_blocks + right_blocks), default=0)
            ]
            bottom_spanning = [b for b in spanning_blocks if b not in top_spanning]

            if top_spanning:
                all_cols.append(top_spanning)
            all_cols.append(left_blocks)
            all_cols.append(right_blocks)
            if bottom_spanning:
                all_cols.append(bottom_spanning)
            return all_cols

        return [list(blocks)]

    @staticmethod
    def _normalize_for_comparison(text: str) -> str:
        """Normalize text for cross-page comparison, stripping variable digits/dates."""
        # Replace numbers with '#' so 'Page 1 of 5' and 'Page 2 of 5' match 'Page # of #'
        cleaned = re.sub(r"\d+", "#", text.strip())
        # Collapse whitespace
        cleaned = re.sub(r"\s+", " ", cleaned)
        return cleaned.lower()
