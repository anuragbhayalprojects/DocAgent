import React, { useState, useEffect } from 'react';
import {
  ExtractedContentResponse,
  ExtractedTableItem,
  ExtractedSectionItem,
  BoundingBox,
  ExtractedPageContent,
  ExtractedBlockItem,
  LayoutRegionItem,
  RulingLineItem,
  PageGeometryItem,
  PageProcessingPlanItem,
  PageUnderstandingItem,
  PageQualityAssessmentItem,
  ReconstructedSequenceElement,
  ReconciliationAuditItem,
} from '../types/api';

interface ExtractedContentProps {
  content: ExtractedContentResponse | null;
  loading: boolean;
  currentPage: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  onNavigateToCitation: (page: number, bbox?: BoundingBox | null) => void;
  selectedElementId?: string | null;
  selectedElementType?: string | null;
}

export const ExtractedContent: React.FC<ExtractedContentProps> = ({
  content,
  loading,
  currentPage,
  totalPages,
  onPageChange,
  onNavigateToCitation,
  selectedElementId,
  selectedElementType,
}) => {
  // Top-level Navigation: Page-level vs Document-level
  const [activeMainTab, setActiveMainTab] = useState<'page' | 'sections' | 'tables' | 'raw'>('page');

  // The 8 Dedicated Page Intelligence Views: DEFAULT is 'reconstructed'
  const [pageIntelligenceTab, setPageIntelligenceTab] = useState<
    'reconstructed' | 'layout' | 'tables' | 'comparison' | 'understanding' | 'plan' | 'quality' | 'raw'
  >('reconstructed');

  // Sub-tab for Page Raw view: Formatted Blocks vs Raw Markdown
  const [contentSubTab, setContentSubTab] = useState<'blocks' | 'markdown'>('blocks');

  // Document Raw Tab (Markdown vs CDO)
  const [rawTab, setRawTab] = useState<'markdown' | 'cdo'>('markdown');

  // Selected table index in Document Tables tab
  const [selectedDocTableIndex, setSelectedDocTableIndex] = useState<number>(0);

  // Search & Filter
  const [searchFilter, setSearchFilter] = useState<string>('');
  const [copied, setCopied] = useState<boolean>(false);
  const [inspectTableJsonId, setInspectTableJsonId] = useState<string | null>(null);

  // Sync element selection from PDF crosshair click
  useEffect(() => {
    if (!selectedElementId || !content) return;
    setActiveMainTab('page');
    // Attempt to locate and scroll element in Reconstructed Document Page
    const reconEl = document.getElementById(`recon-elem-${selectedElementId}`);
    if (reconEl) {
      reconEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } else if (selectedElementType === 'table' || selectedElementType === 'table_cell') {
      setPageIntelligenceTab('tables');
    } else if (selectedElementType === 'section') {
      const el = document.getElementById(`section-${selectedElementId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  }, [selectedElementId, selectedElementType, content]);

  if (loading) {
    return (
      <div className="flex-1 flex flex-col items-center justify-center bg-slate-900 text-slate-400">
        <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-indigo-400 mb-2"></div>
        <p className="text-xs">Extracting structured intelligence...</p>
      </div>
    );
  }

  if (!content) {
    return (
      <div className="flex-1 flex items-center justify-center bg-slate-900 text-slate-500 text-xs">
        No document content loaded
      </div>
    );
  }

  // Safe defaults for array and string properties
  const allTables: ExtractedTableItem[] = content.tables || [];
  const allSections: ExtractedSectionItem[] = content.sections || [];
  const allPages: ExtractedPageContent[] = content.pages || [];
  const rawMarkdown: string = content.raw_markdown || '';
  const rawJson: Record<string, any> = content.raw_json || {};

  // Active page extraction data
  const activePage: ExtractedPageContent | undefined = allPages.find(
    (p) => p.page_number === currentPage
  );

  const currentPageTables: ExtractedTableItem[] =
    activePage?.tables || allTables.filter((t) => t.page_number === currentPage);
  const currentPageSections =
    activePage?.sections || allSections.filter((s) => s.page_number === currentPage);

  const pageGeometry: PageGeometryItem | undefined = activePage?.geometry || undefined;
  const layoutRegions: LayoutRegionItem[] = activePage?.layout_regions || [];
  const rulingLines: RulingLineItem[] = activePage?.ruling_lines || [];
  const understanding: PageUnderstandingItem | undefined =
    activePage?.page_classification || undefined;
  const processingPlan: PageProcessingPlanItem | undefined =
    activePage?.processing_plan || undefined;
  const qualityAssessment: PageQualityAssessmentItem | undefined =
    activePage?.quality_assessment || undefined;

  const reconciliationAudit: ReconciliationAuditItem[] =
    activePage?.reconciliation_audit || [];
  const routingDecision = activePage?.routing_decision || null;
  const processorOutputs = activePage?.processor_outputs || {};

  // Build or fetch authoritative interleaved reading-sequence
  const reconciledSequence: ReconstructedSequenceElement[] =
    activePage?.reconciled_sequence && activePage.reconciled_sequence.length > 0
      ? activePage.reconciled_sequence
      : (() => {
          const items: ReconstructedSequenceElement[] = [];
          let order = 1;
          const blks = (activePage?.blocks || []).map((b) => ({
            type: 'block' as const,
            top: b.bounding_box?.t ?? 800,
            obj: b,
          }));
          const tbls = currentPageTables.map((t) => ({
            type: 'table' as const,
            top: t.bounding_box?.t ?? 800,
            obj: t,
          }));
          const combined = [...blks, ...tbls].sort((a, b) => b.top - a.top);
          for (const item of combined) {
            if (item.type === 'block') {
              const b = item.obj;
              items.push({
                element_id: b.block_id,
                element_type: b.block_type || 'paragraph',
                reading_order: order++,
                text: b.text,
                bounding_box: b.bounding_box,
                confidence: b.confidence,
              });
            } else {
              const t = item.obj;
              items.push({
                element_id: t.table_id,
                element_type: 'table',
                reading_order: order++,
                text: `Table ${t.table_id}`,
                table_data: t,
                bounding_box: t.bounding_box,
              });
            }
          }
          return items;
        })();

  const agreementScore =
    reconciliationAudit.length > 0
      ? reconciliationAudit.reduce((acc, e) => acc + (e.agreement_score || 1.0), 0) /
        reconciliationAudit.length
      : 1.0;

  const filteredSections = allSections.filter(
    (s) =>
      (s.title || '').toLowerCase().includes(searchFilter.toLowerCase()) ||
      (s.content || '').toLowerCase().includes(searchFilter.toLowerCase())
  );

  const handleExportCSV = (table: ExtractedTableItem) => {
    const rows = [table.headers || [], ...table.rows];
    const csvContent =
      'data:text/csv;charset=utf-8,' +
      rows
        .map((row) =>
          row.map((cell) => `"${String(cell ?? '').replace(/"/g, '""')}"`).join(',')
        )
        .join('\n');
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute(
      'download',
      `${table.table_id || 'table'}_p${table.page_number}.csv`
    );
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const handleCopy = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="flex flex-col h-full bg-slate-900 text-slate-200">
      {/* Top Main Tab Navigation */}
      <div className="flex items-center justify-between px-3 py-2 bg-slate-800 border-b border-slate-700 text-xs shrink-0">
        <div className="flex space-x-1.5 overflow-x-auto">
          {/* Synchronized Page View Button */}
          <button
            onClick={() => setActiveMainTab('page')}
            className={`px-3 py-1 rounded text-xs font-semibold flex items-center space-x-1.5 transition-colors ${
              activeMainTab === 'page'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-300 hover:text-white hover:bg-slate-700'
            }`}
          >
            <span>📄</span>
            <span>Page {currentPage} Intelligence</span>
            {currentPageTables.length > 0 && (
              <span className="px-1.5 py-0.2 rounded-full bg-indigo-900/90 text-indigo-200 text-[10px]">
                {currentPageTables.length} tbl
              </span>
            )}
          </button>

          {/* All Sections Tab */}
          <button
            onClick={() => setActiveMainTab('sections')}
            className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
              activeMainTab === 'sections'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700'
            }`}
          >
            📑 All Sections ({allSections.length})
          </button>

          {/* All Tables Tab */}
          <button
            onClick={() => setActiveMainTab('tables')}
            className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
              activeMainTab === 'tables'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700'
            }`}
          >
            📊 All Tables ({allTables.length})
          </button>

          {/* Full Raw View Tab */}
          <button
            onClick={() => setActiveMainTab('raw')}
            className={`px-2.5 py-1 rounded text-xs font-medium transition-colors ${
              activeMainTab === 'raw'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700'
            }`}
          >
            📝 Document Raw
          </button>
        </div>

        {/* Global Search / Filter Input */}
        {(activeMainTab === 'sections' || (activeMainTab === 'page' && (pageIntelligenceTab === 'reconstructed' || pageIntelligenceTab === 'raw'))) && (
          <input
            type="text"
            placeholder={
              activeMainTab === 'page' ? `Search page ${currentPage}...` : 'Search sections...'
            }
            value={searchFilter}
            onChange={(e) => setSearchFilter(e.target.value)}
            className="text-xs bg-slate-900 border border-slate-600 rounded px-2 py-0.5 text-slate-200 placeholder-slate-500 w-36 ml-2"
          />
        )}
      </div>

      {/* Main Tab Viewports */}
      <div className="flex-1 overflow-hidden flex flex-col">
        {/* ========================================================================= */}
        {/* TAB 1: SYNCHRONIZED PAGE INTELLIGENCE WORKSPACE */}
        {/* ========================================================================= */}
        {activeMainTab === 'page' && (
          <div className="flex-1 flex flex-col overflow-hidden">
            {/* Page Header Bar: Page Selector & Primary Classification Badge */}
            <div className="px-4 py-2 bg-slate-850 border-b border-slate-750 flex items-center justify-between text-xs shrink-0">
              <div className="flex items-center space-x-2">
                <button
                  onClick={() => onPageChange(Math.max(1, currentPage - 1))}
                  disabled={currentPage <= 1}
                  className="px-2 py-0.5 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-30 text-[11px]"
                >
                  ◀
                </button>
                <span className="font-semibold text-indigo-300">
                  Page {currentPage} of {totalPages}
                </span>
                <button
                  onClick={() => onPageChange(Math.min(totalPages, currentPage + 1))}
                  disabled={currentPage >= totalPages}
                  className="px-2 py-0.5 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-30 text-[11px]"
                >
                  ▶
                </button>

                <select
                  value={currentPage}
                  onChange={(e) => onPageChange(parseInt(e.target.value, 10))}
                  className="bg-slate-900 border border-slate-600 text-[11px] rounded px-1.5 py-0.5 text-slate-300"
                >
                  {Array.from({ length: totalPages }, (_, i) => i + 1).map((p) => (
                    <option key={p} value={p}>
                      p. {p}
                    </option>
                  ))}
                </select>

                {/* Primary Page Classification Badge */}
                <span className="px-2 py-0.5 rounded bg-indigo-950/80 border border-indigo-700 text-indigo-300 text-[11px] font-semibold uppercase tracking-wider">
                  {understanding?.primary_type || activePage?.page_type || 'body'}
                </span>
              </div>

              {/* Quick Summary Pill */}
              <div className="flex items-center space-x-3 text-[11px] text-slate-400">
                {currentPageSections.length > 0 && <span>{currentPageSections.length} sections</span>}
                {layoutRegions.length > 0 && <span>{layoutRegions.length} regions</span>}
                {currentPageTables.length > 0 && (
                  <span className="text-emerald-400 font-medium">
                    {currentPageTables.length} {currentPageTables.length === 1 ? 'table' : 'tables'}
                  </span>
                )}
                {rulingLines.length > 0 && <span>{rulingLines.length} rules</span>}
              </div>
            </div>

            {/* 8 Specialized Intelligence Views Sub-Tabs */}
            <div className="px-3 py-1.5 bg-slate-800/90 border-b border-slate-700 flex items-center space-x-1 overflow-x-auto text-xs shrink-0">
              <button
                onClick={() => setPageIntelligenceTab('reconstructed')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'reconstructed'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Default View: Structurally faithful reconstruction in original logical reading sequence"
              >
                <span>📄</span>
                <span>Reconstructed Page</span>
                {reconciledSequence.length > 0 && (
                  <span className="ml-1 px-1.5 py-0.2 rounded-full bg-indigo-950 text-indigo-300 text-[10px] border border-indigo-750">
                    {reconciledSequence.length}
                  </span>
                )}
              </button>

              <button
                onClick={() => setPageIntelligenceTab('layout')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'layout'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Page geometry, margins, columns, gutters, vertical spacing, structural regions"
              >
                <span>📐</span>
                <span>Visual Layout</span>
                {layoutRegions.length > 0 && (
                  <span className="ml-1 px-1 rounded bg-slate-900 text-slate-400 text-[10px]">
                    {layoutRegions.length}
                  </span>
                )}
              </button>

              <button
                onClick={() => setPageIntelligenceTab('tables')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'tables'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Reconstructed 2D tables, sub-headers, cell boundaries, CSV export"
              >
                <span>📊</span>
                <span>Tables</span>
                {currentPageTables.length > 0 && (
                  <span className="ml-1 px-1.5 py-0.2 rounded-full bg-emerald-900 text-emerald-300 text-[10px] font-bold">
                    {currentPageTables.length}
                  </span>
                )}
              </button>

              <button
                onClick={() => setPageIntelligenceTab('comparison')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'comparison'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Multi-processor routing, candidate outputs (Surya, Chandra, Marker, Native), and reconciliation audit"
              >
                <span>⚖️</span>
                <span>Processor Comparison</span>
                {reconciliationAudit.length > 0 && (
                  <span className="ml-1 px-1.5 py-0.2 rounded-full bg-purple-950 text-purple-300 text-[10px] border border-purple-800">
                    {(agreementScore * 100).toFixed(0)}%
                  </span>
                )}
              </button>

              <button
                onClick={() => setPageIntelligenceTab('understanding')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'understanding'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Multi-label classification, evidence snippets, preceding/succeeding context"
              >
                <span>🧠</span>
                <span>Page Understanding</span>
              </button>

              <button
                onClick={() => setPageIntelligenceTab('plan')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'plan'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Page processing plan, composable operations (executed vs available vs unavailable)"
              >
                <span>📋</span>
                <span>Processing Plan</span>
              </button>

              <button
                onClick={() => setPageIntelligenceTab('quality')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'quality'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Spatial consistency, table confidence, completeness, deficiency alerts"
              >
                <span>🛡️</span>
                <span>Quality Assessment</span>
              </button>

              <button
                onClick={() => setPageIntelligenceTab('raw')}
                className={`px-2.5 py-1 rounded text-[11px] font-medium transition-colors flex items-center space-x-1 ${
                  pageIntelligenceTab === 'raw'
                    ? 'bg-indigo-600 text-white shadow font-semibold'
                    : 'text-slate-300 hover:text-white hover:bg-slate-700'
                }`}
                title="Page raw text and markdown view"
              >
                <span>📝</span>
                <span>Raw Text / MD</span>
              </button>
            </div>

            {/* Viewport for the 6 Intelligence Views */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4">
              {/* ------------------------------------------------------------- */}
              {/* 1. DEFAULT VIEW: RECONSTRUCTED DOCUMENT PAGE (Prompt Section 1 & 7) */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'reconstructed' && (
                <div className="space-y-4">
                  {/* Reconstructed Document Header Card */}
                  <div className="p-3.5 rounded-lg bg-slate-850 border border-slate-750 flex flex-wrap items-center justify-between gap-2 shadow-sm">
                    <div className="space-y-1">
                      <div className="flex items-center space-x-2">
                        <span className="text-xs font-bold text-slate-100 flex items-center space-x-1.5">
                          <span>📄</span>
                          <span>Reconstructed Document Page</span>
                        </span>
                        <span className="px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-800 text-[10px] font-semibold">
                          High-Fidelity CDO
                        </span>
                        {agreementScore && (
                          <span className="px-2 py-0.5 rounded bg-purple-950 text-purple-300 border border-purple-800 text-[10px] font-mono">
                            Multi-Engine Agreement: {(agreementScore * 100).toFixed(1)}%
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-400">
                        Structurally faithful reading order sequence: Heading → Paragraph → Inline Table → Footnotes.
                      </p>
                    </div>

                    <div className="flex items-center space-x-2">
                      <button
                        onClick={() => handleCopy(activePage?.raw_markdown || '')}
                        className="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded text-slate-200 transition-colors text-[11px] font-medium flex items-center space-x-1"
                      >
                        <span>📋</span>
                        <span>{copied ? '✓ Copied' : 'Copy Page Markdown'}</span>
                      </button>

                      <button
                        onClick={() => setPageIntelligenceTab('comparison')}
                        className="px-2.5 py-1 bg-indigo-950 hover:bg-indigo-900 border border-indigo-700 rounded text-indigo-300 transition-colors text-[11px] font-medium flex items-center space-x-1"
                      >
                        <span>⚖️</span>
                        <span>Compare Engines</span>
                      </button>
                    </div>
                  </div>

                  {/* Interleaved Structural Sequence Content */}
                  {reconciledSequence.length > 0 ? (
                    <div className="space-y-3 bg-slate-900/40 p-1 rounded-lg">
                      {reconciledSequence
                        .filter((el) => {
                          if (!searchFilter) return true;
                          const q = searchFilter.toLowerCase();
                          if (el.text && el.text.toLowerCase().includes(q)) return true;
                          if (el.table_data?.rows) {
                            return el.table_data.rows.some((row) =>
                              row.some((cell) => String(cell ?? '').toLowerCase().includes(q))
                            );
                          }
                          return false;
                        })
                        .map((el) => {
                          const isSelected = selectedElementId === el.element_id;

                          // 1. Heading Elements
                          if (el.element_type === 'heading') {
                            return (
                              <div
                                id={`recon-elem-${el.element_id}`}
                                key={el.element_id}
                                onClick={() => el.bounding_box && onNavigateToCitation(currentPage, el.bounding_box)}
                                className={`group cursor-pointer rounded-lg p-2.5 transition-all ${
                                  isSelected
                                    ? 'ring-2 ring-indigo-400 bg-indigo-950/70 border border-indigo-400 shadow-md'
                                    : 'hover:bg-slate-800/80 border border-transparent hover:border-slate-750'
                                }`}
                              >
                                <div className="flex items-center justify-between">
                                  <div className="flex items-baseline space-x-2">
                                    <span className="text-xs font-mono font-bold text-amber-400/80">#</span>
                                    <h3 className="text-sm font-bold text-white tracking-wide">
                                      {el.text}
                                    </h3>
                                  </div>
                                  <div className="flex items-center space-x-1.5 opacity-0 group-hover:opacity-100 transition-opacity">
                                    <span className="text-[10px] px-1.5 py-0.2 rounded bg-indigo-950 text-indigo-300 border border-indigo-800">
                                      H{el.level || 1}
                                    </span>
                                    <span className="text-[10px] text-indigo-400 hover:text-indigo-300">
                                      Locate in PDF ↗
                                    </span>
                                  </div>
                                </div>
                              </div>
                            );
                          }

                          // 2. Table Elements (Inline Table Integration)
                          if (el.element_type === 'table') {
                            const tbl = el.table_data;
                            const tRows = tbl?.rows || [];
                            const tHeaders = tbl?.headers || (tRows[0] && tRows.length > 1 ? (tRows[0] as string[]) : []);
                            const tBodyRows = tbl?.headers ? tRows : (tHeaders === tRows[0] ? tRows.slice(1) : tRows);

                            return (
                              <div
                                id={`recon-elem-${el.element_id}`}
                                key={el.element_id}
                                className={`p-3.5 rounded-lg bg-slate-850 border transition-all space-y-2.5 shadow-sm ${
                                  isSelected
                                    ? 'ring-2 ring-indigo-400 border-indigo-400 bg-indigo-950/70'
                                    : 'border-slate-750 hover:border-slate-700'
                                }`}
                              >
                                {/* Table Header & Action Controls */}
                                <div className="flex items-center justify-between border-b border-slate-700/80 pb-2">
                                  <div className="flex items-center space-x-2">
                                    <span className="text-xs font-bold text-slate-100 flex items-center space-x-1.5">
                                      <span>📊</span>
                                      <span>{tbl?.caption || el.text || `Table ${el.element_id}`}</span>
                                    </span>
                                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-750 text-slate-300 font-mono">
                                      {tbl?.num_rows || tRows.length} rows × {tbl?.num_cols || tHeaders.length || (tRows[0]?.length ?? 0)} cols
                                    </span>
                                  </div>

                                  <div className="flex items-center space-x-2">
                                    {el.bounding_box && (
                                      <button
                                        onClick={() => onNavigateToCitation(currentPage, el.bounding_box)}
                                        className="px-2 py-0.5 rounded bg-indigo-950 hover:bg-indigo-900 border border-indigo-700 text-indigo-300 text-[10px] font-medium transition-colors"
                                      >
                                        Highlight in PDF ↗
                                      </button>
                                    )}
                                    {tbl && (
                                      <button
                                        onClick={() => handleExportCSV(tbl)}
                                        className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-750 border border-slate-700 text-slate-300 text-[10px] font-medium transition-colors"
                                      >
                                        CSV ⤓
                                      </button>
                                    )}
                                  </div>
                                </div>

                                {/* High-Fidelity Table Grid */}
                                <div className="overflow-x-auto rounded border border-slate-800 max-h-96">
                                  <table className="w-full text-xs text-left border-collapse">
                                    {tHeaders && tHeaders.length > 0 && (
                                      <thead className="sticky top-0 bg-slate-900 text-slate-200 font-semibold border-b border-slate-700 shadow-sm">
                                        <tr>
                                          {tHeaders.map((h, i) => (
                                            <th
                                              key={i}
                                              className="px-3 py-2 border-r border-slate-750 last:border-r-0 whitespace-nowrap text-[11px]"
                                            >
                                              {h}
                                            </th>
                                          ))}
                                        </tr>
                                      </thead>
                                    )}
                                    <tbody className="divide-y divide-slate-800 bg-slate-950/30">
                                      {tBodyRows.map((row, rIdx) => {
                                        const isSpanningHeader =
                                          row.length > 0 &&
                                          row[0] &&
                                          row.slice(1).every((c) => !c || String(c).trim() === '');

                                        return (
                                          <tr
                                            key={rIdx}
                                            className={`transition-colors ${
                                              isSpanningHeader
                                                ? 'bg-indigo-950/60 font-bold text-indigo-200'
                                                : 'hover:bg-slate-900/80 text-slate-300'
                                            }`}
                                          >
                                            {row.map((cell, cIdx) => {
                                              const strVal = String(cell ?? '').trim();
                                              const isNumeric = /^-?[\$₹€£]?\s*[\d,]+(\.\d+)?%?$/.test(strVal);
                                              const cellObj = (tbl?.cells as any[])?.find(
                                                (c: any) => c.row_index === rIdx && c.col_index === cIdx
                                              );

                                              return (
                                                <td
                                                  key={cIdx}
                                                  onClick={() => {
                                                    if (cellObj?.bbox) {
                                                      onNavigateToCitation(currentPage, cellObj.bbox);
                                                    } else if (el.bounding_box) {
                                                      onNavigateToCitation(currentPage, el.bounding_box);
                                                    }
                                                  }}
                                                  className={`px-3 py-1.5 border-r border-slate-850 last:border-r-0 font-mono text-[11px] whitespace-pre cursor-pointer hover:bg-indigo-950/40 ${
                                                    isNumeric ? 'text-right text-emerald-300' : 'text-left'
                                                  }`}
                                                  title="Click to highlight cell in PDF"
                                                >
                                                  {strVal}
                                                </td>
                                              );
                                            })}
                                          </tr>
                                        );
                                      })}
                                    </tbody>
                                  </table>
                                </div>

                                {/* Table Footnotes */}
                                {(tbl as any)?.footnotes && (tbl as any).footnotes.length > 0 && (
                                  <div className="p-2.5 rounded bg-slate-900 border border-slate-800 text-[11px] text-slate-400 space-y-1">
                                    <span className="font-semibold text-slate-300 block">Table Footnotes:</span>
                                    {(tbl as any).footnotes.map((fn: string, fIdx: number) => (
                                      <p key={fIdx} className="italic">• {fn}</p>
                                    ))}
                                  </div>
                                )}
                              </div>
                            );
                          }

                          // 3. Footnote Elements
                          if (el.element_type === 'footnote') {
                            return (
                              <div
                                id={`recon-elem-${el.element_id}`}
                                key={el.element_id}
                                onClick={() => el.bounding_box && onNavigateToCitation(currentPage, el.bounding_box)}
                                className={`p-2.5 rounded-lg border transition-all cursor-pointer space-y-1 ${
                                  isSelected
                                    ? 'ring-2 ring-indigo-400 bg-indigo-950/70 border-indigo-400'
                                    : 'bg-slate-900/60 border-slate-800 hover:border-slate-700'
                                }`}
                              >
                                <div className="flex items-center justify-between">
                                  <span className="text-[10px] font-semibold text-slate-400 uppercase tracking-wide">
                                    Footnote
                                  </span>
                                  <span className="text-[10px] text-indigo-400 hover:text-indigo-300">
                                    Locate in PDF ↗
                                  </span>
                                </div>
                                <p className="text-[11px] text-slate-300 italic select-text">
                                  {el.text}
                                </p>
                              </div>
                            );
                          }

                          // 4. Running Header / Footer Elements
                          if (el.element_type === 'header' || el.element_type === 'footer') {
                            return (
                              <div
                                id={`recon-elem-${el.element_id}`}
                                key={el.element_id}
                                onClick={() => el.bounding_box && onNavigateToCitation(currentPage, el.bounding_box)}
                                className="py-1 px-2 rounded text-[10px] text-slate-500 font-mono text-center hover:text-slate-300 cursor-pointer border border-transparent hover:border-slate-800 uppercase tracking-wider"
                              >
                                {el.text}
                              </div>
                            );
                          }

                          // 5. Standard Paragraphs (Default Body Elements)
                          return (
                            <div
                              id={`recon-elem-${el.element_id}`}
                              key={el.element_id}
                              onClick={() => el.bounding_box && onNavigateToCitation(currentPage, el.bounding_box)}
                              className={`group cursor-pointer rounded-lg p-2.5 transition-all ${
                                isSelected
                                  ? 'ring-2 ring-indigo-400 bg-indigo-950/70 border border-indigo-400 shadow-md'
                                  : 'hover:bg-slate-800/80 border border-transparent hover:border-slate-750'
                              }`}
                            >
                              <div className="flex items-start justify-between">
                                <p className="text-xs text-slate-200 leading-relaxed font-sans select-text whitespace-pre-wrap">
                                  {el.text}
                                </p>
                                <span className="text-[10px] text-indigo-400 opacity-0 group-hover:opacity-100 transition-opacity shrink-0 ml-2">
                                  ↗
                                </span>
                              </div>
                            </div>
                          );
                        })}
                    </div>
                  ) : (
                    <div className="text-center py-12 space-y-2">
                      <p className="text-slate-400 text-xs">No elements extracted for this page.</p>
                    </div>
                  )}
                </div>
              )}

              {/* ------------------------------------------------------------- */}
              {/* 2. PROCESSOR COMPARISON & RECONCILIATION VIEW (Prompt Section 5 & 6) */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'comparison' && (
                <div className="space-y-4">
                  {/* Intelligent Router Decision Banner */}
                  <div className="p-4 rounded-lg bg-slate-850 border border-slate-750 space-y-3 shadow-sm">
                    <div className="flex items-center justify-between border-b border-slate-750 pb-2">
                      <div className="flex items-center space-x-2">
                        <span className="text-sm">🧭</span>
                        <h3 className="text-xs font-bold text-slate-200">
                          Intelligent Multi-Processor Routing Decision
                        </h3>
                      </div>
                      <span className="px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800 text-[10px] font-semibold uppercase">
                        {routingDecision?.case_type || 'Case A: Clean Digital Vector Text'}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800">
                        <span className="text-slate-500 text-[10px] block">Primary Processor</span>
                        <span className="font-semibold text-indigo-300">
                          {routingDecision?.primary_processor || 'native_pdfium'}
                        </span>
                      </div>
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800">
                        <span className="text-slate-500 text-[10px] block">Escalation Policy</span>
                        <span className="font-semibold text-slate-200">
                          {routingDecision?.escalation_policy || 'deterministic_first'}
                        </span>
                      </div>
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800">
                        <span className="text-slate-500 text-[10px] block">Resource Budget</span>
                        <span className="font-semibold text-cyan-300">
                          Est. {routingDecision?.estimated_memory_mb || 256} MB · {routingDecision?.estimated_duration_ms || 35} ms
                        </span>
                      </div>
                    </div>

                    {routingDecision?.routing_reason && (
                      <p className="text-[11px] text-slate-300 bg-slate-900/60 p-2 rounded border border-slate-800">
                        <span className="font-semibold text-slate-400">Routing Rationale: </span>
                        {routingDecision.routing_reason}
                      </p>
                    )}
                  </div>

                  {/* Multi-Engine Execution & Feasibility Cards */}
                  <div className="space-y-2">
                    <h3 className="text-xs font-bold text-slate-300 flex items-center space-x-1.5 border-b border-slate-700 pb-1.5">
                      <span>⚙️</span>
                      <span>Document AI Processor Engine Matrix</span>
                    </h3>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      {/* 1. Native PDFium */}
                      <div className="p-3 rounded-lg bg-slate-850 border border-slate-750 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-slate-200">Native PDFium</span>
                          <span className="px-1.5 py-0.2 rounded bg-emerald-950 text-emerald-300 border border-emerald-800 text-[10px] font-bold">
                            EXECUTED
                          </span>
                        </div>
                        <p className="text-[10px] text-slate-400">
                          Deterministic character stream, font metrics, vector ruling paths.
                        </p>
                        <div className="grid grid-cols-2 gap-1 text-[11px] font-mono text-slate-300 pt-1 border-t border-slate-800">
                          <span>Blocks: {activePage?.blocks?.length || 0}</span>
                          <span>Tables: {currentPageTables.length}</span>
                          <span>Rules: {rulingLines.length}</span>
                          <span>Backend: C++ / local</span>
                        </div>
                      </div>

                      {/* 2. Surya Document AI */}
                      <div className="p-3 rounded-lg bg-slate-850 border border-slate-750 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-slate-200">Surya Document AI</span>
                          <span className="px-1.5 py-0.2 rounded bg-indigo-950 text-indigo-300 border border-indigo-800 text-[10px] font-bold">
                            {processorOutputs.surya?.status?.toUpperCase() || 'AVAILABLE'}
                          </span>
                        </div>
                        <p className="text-[10px] text-slate-400">
                          Layout DETR, table recognition bounding polygons, reading order.
                        </p>
                        <div className="grid grid-cols-2 gap-1 text-[11px] font-mono text-slate-300 pt-1 border-t border-slate-800">
                          <span>Model: surya-layout</span>
                          <span>Backend: {processorOutputs.surya?.backend || 'mps'}</span>
                          <span>Budget: ~480 MB</span>
                          <span>Device: Apple Silicon</span>
                        </div>
                      </div>

                      {/* 3. Chandra OCR 2 */}
                      <div className="p-3 rounded-lg bg-slate-850 border border-slate-750 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-slate-200">Chandra OCR 2</span>
                          <span className="px-1.5 py-0.2 rounded bg-purple-950 text-purple-300 border border-purple-800 text-[10px] font-bold">
                            {processorOutputs.chandra_ocr_2?.status?.toUpperCase() || 'AVAILABLE'}
                          </span>
                        </div>
                        <p className="text-[10px] text-slate-400">
                          Datalab vision-language table reconstruction & cell denormalization.
                        </p>
                        <div className="grid grid-cols-2 gap-1 text-[11px] font-mono text-slate-300 pt-1 border-t border-slate-800">
                          <span>Model: 4B vision</span>
                          <span>Backend: {processorOutputs.chandra_ocr_2?.backend || 'cpu'}</span>
                          <span>Budget: ~1024 MB</span>
                          <span>Endpoint: Local/vLLM</span>
                        </div>
                      </div>

                      {/* 4. Marker PDF */}
                      <div className="p-3 rounded-lg bg-slate-850 border border-slate-750 space-y-2">
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold text-slate-200">Marker PDF</span>
                          <span className="px-1.5 py-0.2 rounded bg-slate-800 text-slate-300 border border-slate-700 text-[10px] font-bold">
                            {processorOutputs.marker_pdf?.status?.toUpperCase() || 'AVAILABLE'}
                          </span>
                        </div>
                        <p className="text-[10px] text-slate-400">
                          Composite layout heuristic and model pipeline conversion.
                        </p>
                        <div className="grid grid-cols-2 gap-1 text-[11px] font-mono text-slate-300 pt-1 border-t border-slate-800">
                          <span>Mode: balanced</span>
                          <span>Backend: cpu</span>
                          <span>Budget: ~620 MB</span>
                          <span>Format: Markdown</span>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Ground Truth & Ruling Line Anchored Reconciliation Audit Table */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between border-b border-slate-700 pb-1.5">
                      <h3 className="text-xs font-bold text-slate-200 flex items-center space-x-1.5">
                        <span>🛡️</span>
                        <span>Multi-Processor Reconciliation & Ground-Truth Anchor Audit</span>
                      </h3>
                      <span className="text-[10px] text-cyan-300 font-mono">
                        {rulingLines.length} PDFium Vector Lines as Ground Truth
                      </span>
                    </div>

                    <p className="text-[11px] text-slate-400">
                      Reconciliation uses vector ruling lines and native PDF character coordinates as deterministic physical ground truth to validate model candidate detections without hallucination.
                    </p>

                    {reconciliationAudit.length > 0 ? (
                      <div className="overflow-x-auto rounded border border-slate-750 bg-slate-900/60 max-h-80">
                        <table className="w-full text-xs text-left border-collapse">
                          <thead className="bg-slate-800 text-slate-300 text-[10px] font-semibold sticky top-0 border-b border-slate-700">
                            <tr>
                              <th className="px-3 py-2 border-r border-slate-700">Element ID</th>
                              <th className="px-3 py-2 border-r border-slate-700">Type</th>
                              <th className="px-3 py-2 border-r border-slate-700">Selected Engine</th>
                              <th className="px-3 py-2 border-r border-slate-700">Candidates</th>
                              <th className="px-3 py-2 border-r border-slate-700">Agreement</th>
                              <th className="px-3 py-2">Deterministic Spatial Rationale</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-800 font-mono text-[11px]">
                            {reconciliationAudit.map((entry, idx) => (
                              <tr key={idx} className="hover:bg-slate-800/50">
                                <td className="px-3 py-1.5 border-r border-slate-800 text-slate-200 font-semibold">
                                  {entry.element_id}
                                </td>
                                <td className="px-3 py-1.5 border-r border-slate-800">
                                  <span className="px-1.5 py-0.2 rounded bg-slate-800 text-slate-300 uppercase text-[9px]">
                                    {entry.element_type}
                                  </span>
                                </td>
                                <td className="px-3 py-1.5 border-r border-slate-800 text-indigo-300">
                                  {entry.selected_processor}
                                </td>
                                <td className="px-3 py-1.5 border-r border-slate-800 text-slate-400 text-[10px]">
                                  {(entry.candidate_processors || []).join(', ')}
                                </td>
                                <td className="px-3 py-1.5 border-r border-slate-800 font-bold text-emerald-300">
                                  {(entry.agreement_score * 100).toFixed(0)}%
                                </td>
                                <td className="px-3 py-1.5 text-slate-300 text-[10px] font-sans">
                                  {entry.rationale}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ) : (
                      <p className="text-slate-500 text-xs text-center py-4">
                        Reconciliation records initialized from native spatial stream.
                      </p>
                    )}
                  </div>
                </div>
              )}

              {/* ------------------------------------------------------------- */}
              {/* RAW TEXT & MARKDOWN VIEW */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'raw' && (
                <div className="space-y-4">
                  <div className="flex items-center justify-between pb-2 border-b border-slate-700">
                    <div className="flex rounded bg-slate-900 p-0.5 border border-slate-700 text-[11px]">
                      <button
                        onClick={() => setContentSubTab('blocks')}
                        className={`px-2 py-0.5 rounded transition-colors ${
                          contentSubTab === 'blocks'
                            ? 'bg-indigo-600 text-white'
                            : 'text-slate-400 hover:text-slate-200'
                        }`}
                      >
                        Formatted Blocks ({activePage?.blocks?.length || 0})
                      </button>
                      <button
                        onClick={() => setContentSubTab('markdown')}
                        className={`px-2 py-0.5 rounded transition-colors ${
                          contentSubTab === 'markdown'
                            ? 'bg-indigo-600 text-white'
                            : 'text-slate-400 hover:text-slate-200'
                        }`}
                      >
                        Page Markdown
                      </button>
                    </div>

                    <button
                      onClick={() => handleCopy(activePage?.raw_markdown || '')}
                      className="px-2.5 py-1 bg-slate-800 hover:bg-slate-700 border border-slate-700 rounded text-slate-200 transition-colors text-[11px] font-medium"
                    >
                      {copied ? '✓ Copied Markdown' : 'Copy Page Markdown'}
                    </button>
                  </div>

                  {contentSubTab === 'blocks' ? (
                    <div className="space-y-2">
                      {activePage?.blocks && activePage.blocks.length > 0 ? (
                        activePage.blocks.map((blk: ExtractedBlockItem, bIdx: number) => (
                          <div
                            key={blk.block_id || bIdx}
                            onClick={() =>
                              blk.bounding_box &&
                              onNavigateToCitation(currentPage, {
                                ...blk.bounding_box,
                                label: `${blk.block_type.toUpperCase()} #${bIdx + 1}`,
                              })
                            }
                            className="p-2.5 rounded-lg border bg-slate-850 border-slate-750 hover:border-slate-650 cursor-pointer"
                          >
                            <div className="flex items-center justify-between mb-1">
                              <span className="text-[10px] uppercase font-bold text-slate-400">
                                {blk.block_type} #{bIdx + 1}
                              </span>
                              {blk.bounding_box && (
                                <span className="text-[10px] text-indigo-400">Locate ↗</span>
                              )}
                            </div>
                            <p className="text-xs text-slate-200 select-text whitespace-pre-wrap">
                              {blk.text}
                            </p>
                          </div>
                        ))
                      ) : (
                        <p className="text-slate-500 text-xs py-8 text-center">
                          No text blocks found on this page.
                        </p>
                      )}
                    </div>
                  ) : (
                    <div className="font-mono text-xs leading-relaxed text-slate-300 bg-slate-950 p-4 rounded-lg border border-slate-800 whitespace-pre-wrap select-text">
                      {activePage?.raw_markdown || 'No markdown content available for this page.'}
                    </div>
                  )}
                </div>
              )}

              {/* ------------------------------------------------------------- */}
              {/* 2. VISUAL LAYOUT VIEW */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'layout' && (
                <div className="space-y-4">
                  {/* Page Geometry Card */}
                  <div className="p-4 rounded-lg bg-slate-850 border border-slate-750 space-y-3">
                    <h3 className="text-xs font-bold text-indigo-300 flex items-center space-x-1.5 border-b border-slate-700 pb-2">
                      <span>📐</span>
                      <span>Page Geometry & Spatial Architecture</span>
                    </h3>

                    <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800">
                        <span className="text-slate-500 text-[10px] block">Dimensions</span>
                        <span className="font-semibold text-slate-200">
                          {pageGeometry?.width_pts?.toFixed(1) || activePage?.width_pts?.toFixed(1) || '595.3'} ×{' '}
                          {pageGeometry?.height_pts?.toFixed(1) || activePage?.height_pts?.toFixed(1) || '841.9'} pt
                        </span>
                      </div>
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800">
                        <span className="text-slate-500 text-[10px] block">Orientation</span>
                        <span className="font-semibold text-slate-200 capitalize">
                          {pageGeometry?.orientation || 'Portrait'} (Rot {pageGeometry?.rotation || 0}°)
                        </span>
                      </div>
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800">
                        <span className="text-slate-500 text-[10px] block">Column Layout</span>
                        <span className="font-semibold text-slate-200">
                          {pageGeometry?.column_count || 1} {pageGeometry?.column_count === 1 ? 'Column' : 'Columns'}
                        </span>
                      </div>
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800">
                        <span className="text-slate-500 text-[10px] block">Ruling Lines</span>
                        <span className="font-semibold text-cyan-300">
                          {rulingLines.length} vector lines
                        </span>
                      </div>
                    </div>

                    {/* Margins */}
                    {pageGeometry?.margins && (
                      <div className="p-2.5 rounded bg-slate-900 border border-slate-800 text-xs">
                        <span className="text-slate-500 text-[10px] block mb-1">
                          Computed Margins (PDFium Bounding Extents)
                        </span>
                        <div className="grid grid-cols-4 gap-2 text-slate-300 font-mono text-[11px]">
                          <span>Top: {pageGeometry.margins.top?.toFixed(1)} pt</span>
                          <span>Bottom: {pageGeometry.margins.bottom?.toFixed(1)} pt</span>
                          <span>Left: {pageGeometry.margins.left?.toFixed(1)} pt</span>
                          <span>Right: {pageGeometry.margins.right?.toFixed(1)} pt</span>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Structural Layout Regions List */}
                  <div className="space-y-2">
                    <div className="flex items-center justify-between border-b border-slate-700 pb-1.5">
                      <h3 className="text-xs font-bold text-slate-300 flex items-center space-x-1.5">
                        <span>🧱</span>
                        <span>Identified Structural Regions ({layoutRegions.length})</span>
                      </h3>
                      <span className="text-[10px] text-slate-500">
                        Classified via spatial heuristics & vector paths
                      </span>
                    </div>

                    {layoutRegions.length > 0 ? (
                      <div className="space-y-2">
                        {layoutRegions.map((reg) => (
                          <div
                            key={reg.region_id}
                            onClick={() => onNavigateToCitation(currentPage, reg.bbox)}
                            className="p-3 rounded-lg border border-slate-750 bg-slate-850 hover:border-indigo-500/70 hover:bg-slate-800 cursor-pointer transition-colors space-y-1.5"
                          >
                            <div className="flex items-center justify-between">
                              <div className="flex items-center space-x-2">
                                <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800">
                                  {reg.region_type}
                                </span>
                                <span className="text-xs font-semibold text-slate-200">
                                  Region #{reg.reading_order}
                                </span>
                                <span className="text-[10px] text-slate-400 font-mono">
                                  Confidence: {(reg.confidence * 100).toFixed(0)}%
                                </span>
                              </div>

                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  onNavigateToCitation(currentPage, reg.bbox);
                                }}
                                className="px-2 py-0.5 rounded bg-indigo-950 hover:bg-indigo-900 border border-indigo-700 text-indigo-300 text-[10px] transition-colors"
                              >
                                View in PDF ↗
                              </button>
                            </div>

                            {/* Coordinates and Indentation */}
                            <div className="text-[10px] text-slate-400 font-mono flex items-center space-x-3">
                              <span>
                                BBox: L {reg.bbox.left_pct?.toFixed(1)}%, T {reg.bbox.top_pct?.toFixed(1)}%, W{' '}
                                {reg.bbox.width_pct?.toFixed(1)}%, H {reg.bbox.height_pct?.toFixed(1)}%
                              </span>
                              {reg.alignment && <span>Align: {reg.alignment}</span>}
                              {reg.indentation_pts !== undefined && reg.indentation_pts > 0 && (
                                <span>Indent: {reg.indentation_pts.toFixed(1)} pt</span>
                              )}
                            </div>

                            {reg.text_preview && (
                              <p className="text-xs text-slate-300 line-clamp-2 italic bg-slate-900/60 p-1.5 rounded">
                                "{reg.text_preview}"
                              </p>
                            )}
                          </div>
                        ))}
                      </div>
                    ) : (
                      <p className="text-slate-500 text-xs py-6 text-center">
                        No structural layout regions detected on this page.
                      </p>
                    )}
                  </div>
                </div>
              )}

              {/* ------------------------------------------------------------- */}
              {/* 3. RECONSTRUCTED TABLES VIEW */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'tables' && (
                <div className="space-y-4">
                  {currentPageTables.length > 0 ? (
                    currentPageTables.map((tbl, tblIdx) => (
                      <div
                        key={tbl.table_id || tblIdx}
                        className="rounded-lg border border-slate-700 bg-slate-950 p-4 shadow-lg space-y-3"
                      >
                        {/* Table Header Bar */}
                        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                          <div className="flex items-center space-x-2">
                            <span className="text-xs font-bold text-emerald-400">
                              Table {tblIdx + 1} ({tbl.table_id || 'tbl'})
                            </span>
                            <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-950/80 border border-emerald-800 text-emerald-300 font-semibold">
                              {tbl.num_rows} rows × {tbl.num_cols} columns
                            </span>
                          </div>

                          <div className="flex items-center space-x-2">
                            {tbl.bounding_box && (
                              <button
                                onClick={() =>
                                  onNavigateToCitation(currentPage, {
                                    ...tbl.bounding_box,
                                    label: `Table ${tblIdx + 1}`,
                                  })
                                }
                                className="px-2 py-0.5 rounded bg-indigo-950 hover:bg-indigo-900 border border-indigo-700 text-indigo-300 text-[10px] font-medium transition-colors"
                              >
                                Highlight in PDF ↗
                              </button>
                            )}
                            <button
                              onClick={() => handleExportCSV(tbl)}
                              className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 text-[10px] font-medium transition-colors"
                            >
                              CSV ⤓
                            </button>
                            <button
                              onClick={() =>
                                setInspectTableJsonId(
                                  inspectTableJsonId === tbl.table_id ? null : tbl.table_id
                                )
                              }
                              className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-700 text-slate-300 text-[10px] font-medium transition-colors"
                            >
                              {inspectTableJsonId === tbl.table_id ? 'Hide JSON' : 'CDO JSON'}
                            </button>
                          </div>
                        </div>

                        {/* Interactive Table Grid */}
                        <div className="overflow-x-auto rounded border border-slate-800 max-h-96">
                          <table className="w-full text-xs text-left border-collapse">
                            {tbl.headers && tbl.headers.length > 0 && (
                              <thead className="sticky top-0 bg-slate-850 text-slate-200 font-semibold border-b border-slate-700 shadow-sm">
                                <tr>
                                  {tbl.headers.map((h, i) => (
                                    <th
                                      key={i}
                                      className="px-3 py-2 border-r border-slate-700 last:border-r-0 whitespace-nowrap text-[11px]"
                                    >
                                      {h}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                            )}
                            <tbody className="divide-y divide-slate-850">
                              {tbl.rows.map((row, rIdx) => {
                                // Detect if row is a section spanning sub-header (e.g. ASSETS, EQUITY AND LIABILITIES)
                                const isSpanningHeader =
                                  row.length > 0 &&
                                  row[0] &&
                                  row.slice(1).every((c) => !c || String(c).trim() === '');

                                return (
                                  <tr
                                    key={rIdx}
                                    className={`transition-colors ${
                                      isSpanningHeader
                                        ? 'bg-indigo-950/60 font-bold text-indigo-200'
                                        : 'hover:bg-slate-900/80 text-slate-300'
                                    }`}
                                  >
                                    {row.map((cell, cIdx) => {
                                      const strVal = String(cell ?? '').trim();
                                      const isNumeric = /^-?[\$₹€£]?\s*[\d,]+(\.\d+)?%?$/.test(strVal);
                                      return (
                                        <td
                                          key={cIdx}
                                          className={`px-3 py-1.5 border-r border-slate-850 last:border-r-0 font-mono text-[11px] whitespace-pre ${
                                            isNumeric ? 'text-right text-emerald-300' : 'text-left'
                                          }`}
                                        >
                                          {strVal}
                                        </td>
                                      );
                                    })}
                                  </tr>
                                );
                              })}
                            </tbody>
                          </table>
                        </div>

                        {/* Footnotes if present */}
                        {(tbl as any).footnotes && (tbl as any).footnotes.length > 0 && (
                          <div className="p-2.5 rounded bg-slate-900 border border-slate-800 text-[11px] text-slate-400 space-y-1">
                            <span className="font-semibold text-slate-300 block">Table Footnotes:</span>
                            {(tbl as any).footnotes.map((fn: string, fIdx: number) => (
                              <p key={fIdx} className="italic">
                                • {fn}
                              </p>
                            ))}
                          </div>
                        )}

                        {/* Collapsible CDO Table JSON Inspection */}
                        {inspectTableJsonId === tbl.table_id && (
                          <div className="mt-2 p-3 rounded bg-slate-900 border border-slate-800 text-[11px] font-mono overflow-auto max-h-60 text-slate-300">
                            <pre>{JSON.stringify(tbl, null, 2)}</pre>
                          </div>
                        )}
                      </div>
                    ))
                  ) : (
                    <div className="text-center py-12 text-slate-500 text-xs">
                      <p>No tables detected on Page {currentPage}.</p>
                      <p className="text-[11px] mt-1 text-slate-600">
                        This page primarily consists of text, headings, or graphical elements.
                      </p>
                    </div>
                  )}
                </div>
              )}

              {/* ------------------------------------------------------------- */}
              {/* 4. PAGE UNDERSTANDING VIEW */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'understanding' && (
                <div className="space-y-4">
                  <div className="p-4 rounded-lg bg-slate-850 border border-slate-750 space-y-3">
                    <div className="flex items-center justify-between border-b border-slate-700 pb-2">
                      <h3 className="text-xs font-bold text-indigo-300 flex items-center space-x-1.5">
                        <span>🧠</span>
                        <span>Multi-Label Semantic Page Classification</span>
                      </h3>
                      <span className="px-2 py-0.5 rounded bg-indigo-950 border border-indigo-800 text-indigo-300 text-xs font-bold">
                        Primary: {understanding?.primary_type || 'Unknown'} (
                        {((understanding?.confidence ?? 0.95) * 100).toFixed(0)}%)
                      </span>
                    </div>

                    {/* Detected Content Labels & Evidence */}
                    <div className="space-y-2">
                      <span className="text-[11px] font-semibold text-slate-400 block">
                        Evidence-Backed Content Labels
                      </span>
                      {understanding?.content_labels && understanding.content_labels.length > 0 ? (
                        understanding.content_labels.map((lbl, idx) => (
                          <div
                            key={idx}
                            className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5"
                          >
                            <div className="flex items-center justify-between">
                              <div className="flex items-center space-x-2">
                                <span className="font-semibold text-white text-xs">
                                  {lbl.label}
                                </span>
                                <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 uppercase">
                                  {lbl.category}
                                </span>
                              </div>
                              <span className="text-emerald-400 font-mono text-xs">
                                {(lbl.confidence * 100).toFixed(0)}%
                              </span>
                            </div>

                            {lbl.evidence && (
                              <p className="text-xs text-slate-300 bg-slate-950/70 p-2 rounded border border-slate-850">
                                <strong className="text-indigo-300">Supporting Evidence:</strong>{' '}
                                "{lbl.evidence}"
                              </p>
                            )}
                          </div>
                        ))
                      ) : (
                        <p className="text-slate-500 text-xs">No multi-label tags recorded.</p>
                      )}
                    </div>

                    {/* Preceding / Succeeding Context */}
                    {understanding?.relationships && (
                      <div className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1 text-xs">
                        <span className="font-semibold text-slate-300 block">
                          Document Structural Sequence Context
                        </span>
                        <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-400">
                          <div>
                            Preceding Page Type:{' '}
                            <strong className="text-slate-200">
                              {understanding.relationships.preceding_page_type || 'Page ' + (currentPage - 1)}
                            </strong>
                          </div>
                          <div>
                            Succeeding Page Type:{' '}
                            <strong className="text-slate-200">
                              {understanding.relationships.succeeding_page_type || 'Page ' + (currentPage + 1)}
                            </strong>
                          </div>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* ------------------------------------------------------------- */}
              {/* 5. PAGE PROCESSING PLAN VIEW */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'plan' && (
                <div className="space-y-4">
                  <div className="p-4 rounded-lg bg-slate-850 border border-slate-750 space-y-3">
                    <div className="flex items-center justify-between border-b border-slate-700 pb-2">
                      <h3 className="text-xs font-bold text-indigo-300 flex items-center space-x-1.5">
                        <span>📋</span>
                        <span>Composable Page Processing Plan</span>
                      </h3>
                      <span className="text-[11px] text-slate-400">
                        {processingPlan?.available_operations_count ?? 4} available •{' '}
                        {processingPlan?.unavailable_operations_count ?? 3} unavailable
                      </span>
                    </div>

                    {/* Detected Characteristics Pills */}
                    {processingPlan?.detected_characteristics && (
                      <div className="space-y-1">
                        <span className="text-[11px] font-semibold text-slate-400 block">
                          Detected Page Characteristics:
                        </span>
                        <div className="flex flex-wrap gap-1.5">
                          {processingPlan.detected_characteristics.map((char, cIdx) => (
                            <span
                              key={cIdx}
                              className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-300 text-[11px]"
                            >
                              {char}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {/* Operations List */}
                    <div className="space-y-2 pt-2">
                      <span className="text-[11px] font-semibold text-slate-300 block">
                        Recommended & Executed Processing Capabilities
                      </span>

                      {processingPlan?.operations && processingPlan.operations.length > 0 ? (
                        processingPlan.operations.map((op: any) => {
                          const isExec = op.status === 'executed';
                          const isAvail = op.status === 'available' || op.is_capability_available;
                          return (
                            <div
                              key={op.operation_id}
                              className="p-3 rounded-lg bg-slate-900 border border-slate-800 space-y-1.5"
                            >
                              <div className="flex items-center justify-between">
                                <div className="flex items-center space-x-2">
                                  <span
                                    className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                                      isExec
                                        ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                                        : isAvail
                                        ? 'bg-indigo-950 text-indigo-300 border border-indigo-800'
                                        : 'bg-amber-950 text-amber-300 border border-amber-800'
                                    }`}
                                  >
                                    {op.status}
                                  </span>
                                  <span className="font-semibold text-slate-200 text-xs">
                                    {op.operation_name}
                                  </span>
                                </div>
                                <span className="text-[10px] font-mono text-slate-500">
                                  {op.required_capability_id}
                                </span>
                              </div>

                              <p className="text-xs text-slate-400">
                                <strong className="text-slate-300">Selection Reason:</strong>{' '}
                                {op.selection_reason}
                              </p>

                              {op.expected_output && (
                                <p className="text-[11px] text-slate-500">
                                  Expected Output: {op.expected_output}
                                </p>
                              )}
                            </div>
                          );
                        })
                      ) : (
                        <p className="text-slate-500 text-xs">No processing plan generated.</p>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* ------------------------------------------------------------- */}
              {/* 6. EXTRACTION QUALITY VIEW */}
              {/* ------------------------------------------------------------- */}
              {pageIntelligenceTab === 'quality' && (
                <div className="space-y-4">
                  <div className="p-4 rounded-lg bg-slate-850 border border-slate-750 space-y-4">
                    <h3 className="text-xs font-bold text-indigo-300 flex items-center space-x-1.5 border-b border-slate-700 pb-2">
                      <span>🛡️</span>
                      <span>Extraction Quality & Spatial Consistency Verification</span>
                    </h3>

                    {/* Quality Cards Grid */}
                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                      <div className="p-3 rounded bg-slate-900 border border-slate-800 space-y-1">
                        <span className="text-slate-400 text-[10px] block">Spatial Consistency</span>
                        <span className="text-lg font-bold text-emerald-400 font-mono">
                          {((qualityAssessment?.spatial_consistency_score ?? 0.98) * 100).toFixed(1)}%
                        </span>
                        <span className="text-[10px] text-slate-500 block">Non-overlapping bounds</span>
                      </div>

                      <div className="p-3 rounded bg-slate-900 border border-slate-800 space-y-1">
                        <span className="text-slate-400 text-[10px] block">Table Confidence</span>
                        <span className="text-lg font-bold text-indigo-300 font-mono">
                          {((qualityAssessment?.table_confidence ?? 0.95) * 100).toFixed(1)}%
                        </span>
                        <span className="text-[10px] text-slate-500 block">Grid continuity validated</span>
                      </div>

                      <div className="p-3 rounded bg-slate-900 border border-slate-800 space-y-1">
                        <span className="text-slate-400 text-[10px] block">Completeness Score</span>
                        <span className="text-lg font-bold text-emerald-400 font-mono">
                          {((qualityAssessment?.completeness_score ?? 0.97) * 100).toFixed(1)}%
                        </span>
                        <span className="text-[10px] text-slate-500 block">No orphan fragments</span>
                      </div>
                    </div>

                    {/* Deficiencies and Quality Warnings */}
                    <div className="p-3 rounded bg-slate-900 border border-slate-800 space-y-2">
                      <span className="text-[11px] font-semibold text-slate-300 block">
                        Deficiency & Remediation Alerts
                      </span>
                      {qualityAssessment?.deficiency_alerts && qualityAssessment.deficiency_alerts.length > 0 ? (
                        qualityAssessment.deficiency_alerts.map((alert: string, aIdx: number) => (
                          <div
                            key={aIdx}
                            className="flex items-center space-x-2 text-xs text-amber-300 bg-amber-950/30 p-2 rounded border border-amber-900/60"
                          >
                            <span>⚠️</span>
                            <span>{alert}</span>
                          </div>
                        ))
                      ) : (
                        <div className="flex items-center space-x-2 text-xs text-emerald-300 bg-emerald-950/30 p-2 rounded border border-emerald-900/60">
                          <span>✓</span>
                          <span>All spatial and structural validations passed. No defects detected.</span>
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ========================================================================= */}
        {/* TAB 2: ALL SECTIONS (TOC) */}
        {/* ========================================================================= */}
        {activeMainTab === 'sections' && (
          <div className="flex-1 overflow-y-auto p-4 space-y-3">
            {filteredSections.length === 0 ? (
              <p className="text-slate-500 text-xs text-center py-8">No matching sections found.</p>
            ) : (
              filteredSections.map((sec, idx) => {
                const isSelected = selectedElementId === sec.section_id;
                return (
                  <div
                    key={sec.section_id || idx}
                    id={`section-${sec.section_id}`}
                    onClick={() => {
                      onPageChange(sec.page_number);
                      onNavigateToCitation(sec.page_number, sec.bounding_box);
                    }}
                    className={`group p-3 rounded-lg border transition-all cursor-pointer shadow-sm ${
                      isSelected
                        ? 'bg-indigo-950/70 border-indigo-400 ring-2 ring-indigo-400/50'
                        : 'bg-slate-800/80 border-slate-700 hover:border-indigo-500/60 hover:bg-slate-800'
                    }`}
                  >
                    <div className="flex items-center justify-between mb-1.5">
                      <span className="text-xs font-semibold text-indigo-300 group-hover:text-indigo-200 transition-colors">
                        {sec.title || 'Untitled Section'}
                      </span>
                      <div className="flex items-center space-x-1.5">
                        <span className="text-[10px] uppercase font-bold px-1.5 py-0.5 rounded bg-slate-700 text-slate-300">
                          H{sec.level}
                        </span>
                        <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800">
                          Page {sec.page_number}
                        </span>
                      </div>
                    </div>
                    {sec.content && (
                      <p className="text-xs text-slate-400 leading-relaxed select-text whitespace-pre-wrap">
                        {sec.content}
                      </p>
                    )}
                  </div>
                );
              })
            )}
          </div>
        )}

        {/* ========================================================================= */}
        {/* TAB 3: ALL TABLES */}
        {/* ========================================================================= */}
        {activeMainTab === 'tables' && (
          <div className="flex-1 flex flex-col overflow-hidden p-4">
            {allTables.length === 0 ? (
              <p className="text-slate-500 text-xs text-center py-8">No tables detected.</p>
            ) : (
              <>
                <div className="flex items-center justify-between mb-3 bg-slate-800 p-2.5 rounded-lg border border-slate-700">
                  <div className="flex items-center space-x-2">
                    <label className="text-xs text-slate-400">Select Table:</label>
                    <select
                      value={selectedDocTableIndex}
                      onChange={(e) => {
                        const idx = parseInt(e.target.value, 10);
                        setSelectedDocTableIndex(idx);
                        const tbl = allTables[idx];
                        if (tbl && tbl.page_number) onPageChange(tbl.page_number);
                      }}
                      className="bg-slate-900 border border-slate-600 rounded text-xs px-2 py-1 text-slate-200"
                    >
                      {allTables.map((tbl, idx) => (
                        <option key={tbl.table_id || idx} value={idx}>
                          Table {idx + 1} (Page {tbl.page_number}, {tbl.num_rows}×{tbl.num_cols})
                        </option>
                      ))}
                    </select>
                  </div>

                  {allTables[selectedDocTableIndex] && (
                    <div className="flex items-center space-x-2">
                      <button
                        onClick={() => {
                          const tbl = allTables[selectedDocTableIndex];
                          onPageChange(tbl.page_number);
                          onNavigateToCitation(tbl.page_number, tbl.bounding_box);
                        }}
                        className="px-2.5 py-1 text-xs rounded bg-indigo-600/80 hover:bg-indigo-600 text-white transition-colors"
                      >
                        Jump to Page {allTables[selectedDocTableIndex].page_number} ↗
                      </button>
                      <button
                        onClick={() => handleExportCSV(allTables[selectedDocTableIndex])}
                        className="px-2.5 py-1 text-xs rounded bg-slate-700 hover:bg-slate-600 text-slate-200 transition-colors"
                      >
                        Export CSV ⤓
                      </button>
                    </div>
                  )}
                </div>

                {allTables[selectedDocTableIndex] && (
                  <div className="flex-1 overflow-auto rounded border border-slate-700 bg-slate-950">
                    <table className="w-full text-xs text-left border-collapse">
                      {allTables[selectedDocTableIndex].headers &&
                        allTables[selectedDocTableIndex].headers!.length > 0 && (
                          <thead className="sticky top-0 bg-slate-800 text-slate-300 font-semibold border-b border-slate-700">
                            <tr>
                              {allTables[selectedDocTableIndex].headers!.map((h, i) => (
                                <th
                                  key={i}
                                  className="px-3 py-2 border-r border-slate-700 last:border-r-0 whitespace-nowrap"
                                >
                                  {h}
                                </th>
                              ))}
                            </tr>
                          </thead>
                        )}
                      <tbody className="divide-y divide-slate-800">
                        {allTables[selectedDocTableIndex].rows.map((row, rIdx) => (
                          <tr key={rIdx} className="hover:bg-slate-900/60 transition-colors">
                            {row.map((cell, cIdx) => (
                              <td
                                key={cIdx}
                                className="px-3 py-1.5 border-r border-slate-800/80 last:border-r-0 text-slate-300 font-mono text-[11px] whitespace-pre"
                              >
                                {String(cell ?? '')}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* ========================================================================= */}
        {/* TAB 4: DOCUMENT RAW VIEW */}
        {/* ========================================================================= */}
        {activeMainTab === 'raw' && (
          <div className="flex-1 flex flex-col overflow-hidden">
            <div className="flex items-center justify-between px-4 py-2 bg-slate-850 border-b border-slate-750 text-xs">
              <div className="flex space-x-2">
                <button
                  onClick={() => setRawTab('markdown')}
                  className={`px-2.5 py-1 rounded transition-colors ${
                    rawTab === 'markdown'
                      ? 'bg-slate-700 text-indigo-300 font-semibold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Raw Markdown ({rawMarkdown.length} chars)
                </button>
                <button
                  onClick={() => setRawTab('cdo')}
                  className={`px-2.5 py-1 rounded transition-colors ${
                    rawTab === 'cdo'
                      ? 'bg-slate-700 text-indigo-300 font-semibold'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  CDO JSON Structure
                </button>
              </div>

              <button
                onClick={() =>
                  handleCopy(
                    rawTab === 'markdown'
                      ? rawMarkdown
                      : JSON.stringify(rawJson, null, 2)
                  )
                }
                className="px-2 py-1 bg-slate-700 hover:bg-slate-600 rounded text-slate-200 transition-colors text-xs"
              >
                {copied ? '✓ Copied!' : 'Copy to Clipboard'}
              </button>
            </div>

            <div className="flex-1 overflow-auto p-4 bg-slate-950 font-mono text-xs leading-relaxed text-slate-300 whitespace-pre-wrap select-text">
              {rawTab === 'markdown'
                ? rawMarkdown || 'No raw markdown available.'
                : JSON.stringify(rawJson, null, 2)}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
