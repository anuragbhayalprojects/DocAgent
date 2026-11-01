"""DocAgent Document Intelligence Engine.

Phase 2A Implementations:
- Ingestion and SHA-256 content-addressed storage (DocumentIngestionService)
- Technical format detection and binary signature validation (FileFormatDetector)
- Modality detection for digital, scanned, and mixed PDFs (PDFModalityDetector)
- Streaming page rasterization foundation (PDFRenderer)

Phase 2B Implementations:
- Document parsing and layout analysis
- Multimodal OCR routing and table extraction
- Content-addressed figure extraction

Phase 2C Implementations:
- Extensible document taxonomy and multi-label classification (TaxonomyManager, DocumentClassifier)
- Document understanding, structure, and section identification (SectionIdentifier)
- Grounded entity and value extraction (EntityExtractor, ValueExtractor)
- Canonical Document Object (CanonicalDocumentObject)
- Layered verification and deterministic validation (LayeredDocumentValidator)
- Central document understanding service (DocumentUnderstandingService)

Phase 2E Implementations:
- Pipeline engine (DocumentIntelligencePipeline, PipelineContext, PipelineFactory)
- Declarative task recipes and registry (TaskRecipe, RecipeRegistry)
"""

from docagent.document_intelligence.canonical_document.models import (
    CanonicalDocumentObject,
    CDOEntity,
    CDOFigure,
    CDOPage,
    CDORelationship,
    CDOTable,
    ClassificationLabel,
    DocumentClassification,
    DocumentIdentity,
    DocumentMetadata,
    DocumentSection,
    DocumentStructure,
    EntityMention,
    EntityType,
    ExtractedDate,
    ExtractedValue,
    HeadingElement,
    PeriodInfo,
    RelationType,
    SegmentClassification,
    ValueType,
)
from docagent.document_intelligence.classification.classifier import DocumentClassifier
from docagent.document_intelligence.classification.taxonomy import (
    TaxonomyDomain,
    TaxonomyManager,
    TaxonomyNode,
)
from docagent.document_intelligence.config import IngestionConfig, load_ingestion_config
from docagent.document_intelligence.document_understanding.entities import EntityExtractor
from docagent.document_intelligence.document_understanding.sections import SectionIdentifier
from docagent.document_intelligence.document_understanding.service import (
    DocumentUnderstandingService,
)
from docagent.document_intelligence.document_understanding.values import ValueExtractor
from docagent.document_intelligence.extraction.models import (
    BoundingBox,
    DocumentExtractionResult,
    ExtractedBlock,
    ExtractedPage,
    ExtractionMethod,
    ExtractionStatus,
)
from docagent.document_intelligence.extraction.service import DocumentExtractionService
from docagent.document_intelligence.identification.detector import FileFormatDetector
from docagent.document_intelligence.identification.modality import PDFModalityDetector
from docagent.document_intelligence.identification.models import (
    DocumentIdentificationResult,
    DocumentModality,
    PageIdentificationResult,
)
from docagent.document_intelligence.ingestion.models import (
    DocumentRecord,
    DocumentStatus,
    IngestionResult,
)
from docagent.document_intelligence.ingestion.service import DocumentIngestionService
from docagent.document_intelligence.pipeline.factory import PipelineFactory
from docagent.document_intelligence.pipeline.models import (
    PipelineDefinition,
    PipelineExecution,
    PipelineStatus,
    StageStatus,
)
from docagent.document_intelligence.pipeline.pipeline import DocumentIntelligencePipeline
from docagent.document_intelligence.pipeline.pipeline_context import PipelineContext
from docagent.document_intelligence.recipes.models import TaskRecipe
from docagent.document_intelligence.recipes.registry import RecipeRegistry
from docagent.document_intelligence.rendering.models import RenderedPage
from docagent.document_intelligence.rendering.renderer import PDFRenderer
from docagent.document_intelligence.validation.models import (
    ResultClassification,
    ValidationIssue,
    ValidationLayer,
    ValidationReport,
    ValidationSeverity,
    ValidationStatus,
)
from docagent.document_intelligence.validation.validator import LayeredDocumentValidator

__all__ = [
    "BoundingBox",
    "CDOEntity",
    "CDOFigure",
    "CDOPage",
    "CDORelationship",
    "CDOTable",
    "CanonicalDocumentObject",
    "ClassificationLabel",
    "DocumentClassification",
    "DocumentExtractionResult",
    "DocumentExtractionService",
    "DocumentClassifier",
    "DocumentIdentificationResult",
    "DocumentIdentity",
    "DocumentIngestionService",
    "DocumentIntelligencePipeline",
    "DocumentMetadata",
    "DocumentModality",
    "DocumentRecord",
    "DocumentSection",
    "DocumentStatus",
    "DocumentStructure",
    "DocumentUnderstandingService",
    "EntityExtractor",
    "EntityMention",
    "EntityType",
    "ExtractedBlock",
    "ExtractedDate",
    "ExtractedPage",
    "ExtractedValue",
    "ExtractionMethod",
    "ExtractionStatus",
    "FileFormatDetector",
    "HeadingElement",
    "IngestionConfig",
    "IngestionResult",
    "LayeredDocumentValidator",
    "PDFModalityDetector",
    "PDFRenderer",
    "PageIdentificationResult",
    "PeriodInfo",
    "PipelineContext",
    "PipelineDefinition",
    "PipelineExecution",
    "PipelineFactory",
    "PipelineStatus",
    "RecipeRegistry",
    "RelationType",
    "RenderedPage",
    "ResultClassification",
    "SectionIdentifier",
    "SegmentClassification",
    "StageStatus",
    "TaskRecipe",
    "TaxonomyDomain",
    "TaxonomyManager",
    "TaxonomyNode",
    "ValidationIssue",
    "ValidationLayer",
    "ValidationReport",
    "ValidationSeverity",
    "ValidationStatus",
    "ValueExtractor",
    "ValueType",
    "load_ingestion_config",
]
