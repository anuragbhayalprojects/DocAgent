/**
 * TypeScript API contracts for DocAgent End-to-End Application.
 * Synchronized with src/docagent/api/models.py.
 */

export interface BoundingBox {
  l?: number;
  b?: number;
  r?: number;
  t?: number;
  left_pct?: number;
  top_pct?: number;
  width_pct?: number;
  height_pct?: number;
  label?: string;
}

export interface DocumentUploadResponse {
  document_id: string;
  filename: string;
  content_hash: string;
  file_size_bytes: number;
  page_count: number;
  storage_path: string;
  modality: string;
  cdo_available: boolean;
  uploaded_at: string;
}

export interface DocumentMetadataResponse {
  document_id: string;
  filename: string;
  content_hash: string;
  file_size_bytes: number;
  page_count: number;
  modality: string;
  domain?: string | null;
  document_type?: string | null;
  has_cdo: boolean;
}

export interface DocumentListResponse {
  documents: DocumentMetadataResponse[];
  total: number;
}

export interface DocumentPageRenderResponse {
  document_id: string;
  page_number: number;
  width_pts: number;
  height_pts: number;
  dpi: number;
  image_data_base64?: string | null;
  image_path?: string | null;
}

export interface ExtractedSectionItem {
  section_id: string;
  title: string;
  level: number;
  page_number: number;
  content: string;
  bounding_box?: BoundingBox | null;
}

export interface ExtractedTableItem {
  table_id: string;
  page_number: number;
  num_rows: number;
  num_cols: number;
  headers?: string[];
  rows: (string | number | null)[][];
  bounding_box?: BoundingBox | null;
  csv_repr?: string;
  cells?: Record<string, any>[];
  caption?: string;
  footnotes?: string[];
}

export interface ExtractedBlockItem {
  block_id: string;
  block_type: string;
  text: string;
  bounding_box?: BoundingBox | null;
  confidence?: number;
}

export interface LayoutRegionItem {
  region_id: string;
  page_number: number;
  region_type: string;
  bbox: BoundingBox;
  reading_order: number;
  confidence: number;
  indentation_pts?: number;
  alignment?: string;
  child_block_ids?: string[];
  associated_caption_id?: string | null;
  associated_footnote_ids?: string[];
  text_preview: string;
  provenance?: string;
  metadata?: Record<string, any>;
}

export interface RulingLineItem {
  line_id: string;
  page_number: number;
  orientation: 'horizontal' | 'vertical';
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  length_pts: number;
  thickness_pts: number;
  bbox: BoundingBox;
}

export interface PageGeometryItem {
  page_number: number;
  width_pts: number;
  height_pts: number;
  orientation: string;
  rotation: number;
  margins: { top: number; bottom: number; left: number; right: number };
  content_bbox: BoundingBox;
  header_region?: BoundingBox | null;
  footer_region?: BoundingBox | null;
  column_count: number;
  columns: { column_index: number; left_pt: number; right_pt: number; width_pt: number; block_count: number }[];
  vertical_gaps?: number[];
  horizontal_gutters?: number[];
}

export interface PageProcessingOperationItem {
  operation_id: string;
  operation_name: string;
  status: string;
  required_capability_id: string;
  is_capability_available: boolean;
  selection_reason: string;
  expected_output: string;
  dependencies: string[];
  resource_requirements: Record<string, any>;
  confidence: number;
}

export interface PageProcessingPlanItem {
  page_number: number;
  primary_type: string;
  detected_characteristics: string[];
  existing_extraction_status: string;
  quality_deficiencies: string[];
  operations: PageProcessingOperationItem[];
  available_operations_count: number;
  unavailable_operations_count: number;
  plan_confidence: number;
}

export interface PageQualityAssessmentItem {
  spatial_consistency_score: number;
  table_confidence: number;
  layout_regions_count: number;
  ruling_lines_count: number;
  completeness_score: number;
  deficiency_alerts: string[];
}

export interface PageUnderstandingItem {
  page_number: number;
  primary_type: string;
  content_labels: { label: string; category: string; confidence: number; evidence: string; supporting_elements: string[] }[];
  confidence: number;
  section_context?: string | null;
  is_mixed_content: boolean;
  relationships: {
    preceding_page_type?: string | null;
    succeeding_page_type?: string | null;
    is_continuation?: boolean;
  };
}

export interface ExtractedPageContent {
  page_number: number;
  width_pts: number;
  height_pts: number;
  page_type: string;
  sections: ExtractedSectionItem[];
  tables: ExtractedTableItem[];
  blocks: ExtractedBlockItem[];
  headings: string[];
  paragraphs: string[];
  headers: string[];
  footers: string[];
  figures: Record<string, any>[];
  raw_text: string;
  raw_markdown: string;
  geometry?: PageGeometryItem | null;
  layout_regions?: LayoutRegionItem[];
  visual_hierarchy?: Record<string, any> | null;
  page_classification?: PageUnderstandingItem | null;
  processing_plan?: PageProcessingPlanItem | null;
  quality_assessment?: PageQualityAssessmentItem | null;
  ruling_lines?: RulingLineItem[];
  reconciled_sequence?: ReconstructedSequenceElement[];
  reconciliation_audit?: ReconciliationAuditItem[];
  routing_decision?: Record<string, any> | null;
  processor_outputs?: Record<string, any>;
  fidelity_report?: Record<string, any> | null;
}

export interface ReconstructedSequenceElement {
  element_id: string;
  element_type: string; // 'heading' | 'paragraph' | 'table' | 'footnote' | 'header' | 'footer'
  reading_order: number;
  text?: string;
  level?: number | null;
  table_data?: ExtractedTableItem | null;
  bounding_box?: BoundingBox | null;
  confidence?: number;
  evidence_ref?: string | null;
}

export interface ReconciliationAuditItem {
  element_id: string;
  element_type: string;
  selected_processor: string;
  candidate_processors: string[];
  agreement_score: number;
  rationale: string;
  bounding_box?: BoundingBox | null;
  disagreement_details?: Record<string, any>;
}

export interface ProcessorStatusInfo {
  name?: string;
  status: string;
  blocks_count?: number;
  tables_count?: number;
  ruling_lines_count?: number;
  duration_ms?: number;
  memory_mb?: number;
  backend?: string;
  is_local?: boolean;
}

export interface PageProcessorComparisonResponse {
  document_id: string;
  page_number: number;
  routing_decision: Record<string, any>;
  processors: Record<string, ProcessorStatusInfo>;
  reconciled_sequence: ReconstructedSequenceElement[];
  audit_entries: ReconciliationAuditItem[];
  agreement_percentage: number;
  ruling_lines_count: number;
}

export interface ExtractedContentResponse {
  document_id: string;
  filename: string;
  page_count: number;
  sections: ExtractedSectionItem[];
  tables: ExtractedTableItem[];
  pages?: ExtractedPageContent[];
  raw_markdown: string;
  raw_json?: Record<string, any> | null;
  warnings: string[];
}

export interface DocumentChatCitation {
  citation_id: string;
  page_number: number;
  bounding_box?: BoundingBox | null;
  source_text: string;
  element_type: string; // 'section' | 'table' | 'text_block'
  element_id?: string | null;
  confidence?: number | null;
}

export interface DocumentChatRequest {
  document_id: string;
  question: string;
  history?: { role: string; content: string }[];
}

export interface DocumentChatResponse {
  document_id: string;
  question: string;
  answer: string;
  citations: DocumentChatCitation[];
  relevant_sections: string[];
  relevant_tables: string[];
  confidence: number;
  mode: string;
}

export interface DocumentResolveElementResponse {
  document_id: string;
  page_number: number;
  x_pct: number;
  y_pct: number;
  resolved: boolean;
  element_type?: string | null;
  element_id?: string | null;
  title_or_preview?: string | null;
  bounding_box?: BoundingBox | null;
  cell?: {
    row: number;
    col: number;
    text: string;
    cell_id?: string | null;
  } | null;
  candidates_count?: number;
  is_ambiguous?: boolean;
}

export type ModelInstallationStatus = 'INSTALLED' | 'NOT_INSTALLED';
export type ModelCompatibilityStatus = 'SUPPORTED' | 'UNSUPPORTED' | 'NOT_VERIFIED';
export type ModelActivationStatus = 'ENABLED' | 'DISABLED';
export type ModelRuntimeStatus = 'LOADED' | 'UNLOADED' | 'UNKNOWN';
export type ModelExecutionStatus = 'IDLE' | 'EXECUTING';

export interface ModelInfoItem {
  model_id: string;
  provider: string;
  capabilities: string[];
  context_window_tokens: number;
  supports_vision: boolean;
  supports_structured_output: boolean;
  status: string;
  installation_status: ModelInstallationStatus;
  compatibility_status: ModelCompatibilityStatus;
  activation_status: ModelActivationStatus;
  runtime_status: ModelRuntimeStatus;
  execution_status: ModelExecutionStatus;
  is_active: boolean;
  lifecycle_state: string;
  capability_evaluations?: Record<string, string>;
  aliases: string[];
  is_local: boolean;
  priority_rank: number;
  description: string;
}

export interface ModelListResponse {
  models: ModelInfoItem[];
  default_provider: string;
  active_profile: string;
  primary_llm: string;
  available_profiles: string[];
  count: number;
}

export interface SwitchModelProfileRequest {
  profile_id: string;
}

export interface SwitchModelProfileResponse {
  success: boolean;
  active_profile: string;
  primary_llm: string;
  active_models: string[];
  inactive_models: string[];
  message: string;
}


