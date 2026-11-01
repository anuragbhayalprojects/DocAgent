"""Table extraction interfaces and implementations for DocAgent."""

from docagent.document_intelligence.tables.base import BaseTableExtractor
from docagent.document_intelligence.tables.rule_based import RuleBasedTableExtractor

__all__ = ["BaseTableExtractor", "RuleBasedTableExtractor"]
