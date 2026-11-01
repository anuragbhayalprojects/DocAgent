"""Base Document Parser Interface."""

from abc import ABC, abstractmethod
from pathlib import Path

from docagent.document_intelligence.extraction.models import ExtractedPage


class BaseDocumentParser(ABC):
    """Abstract base class for format-specific document parsers."""

    @abstractmethod
    def parse_document(self, path: Path | str, **kwargs: object) -> list[ExtractedPage]:
        """Parse all pages in the specified document."""

    @abstractmethod
    def parse_page(self, path: Path | str, page_number: int, **kwargs: object) -> ExtractedPage:
        """Parse a single page from the specified document."""
