"""Base interface for table extraction in DocAgent (Phase 2B)."""

from abc import ABC, abstractmethod
from collections.abc import Sequence

from docagent.document_intelligence.extraction.models import (
    ExtractedBlock,
    ExtractedTable,
)


class BaseTableExtractor(ABC):
    """Abstract base class for modular table extraction algorithms."""

    @abstractmethod
    def extract_tables(
        self,
        blocks: Sequence[ExtractedBlock],
        page_width: float,
        page_height: float,
        page_number: int,
    ) -> list[ExtractedTable]:
        """Extract structured tables or tabular regions from page blocks.

        Args:
            blocks: Extracted text blocks on the page.
            page_width: Page width in points.
            page_height: Page height in points.
            page_number: Page index (1-based).

        Returns:
            List of ExtractedTable instances with cell grids or region boundaries.
        """
        pass
