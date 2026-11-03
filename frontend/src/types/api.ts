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
}

export interface ExtractedBlockItem {
  block_id: string;
  block_type: string;
  text: string;
  bounding_box?: BoundingBox | null;
  confidence?: number;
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

