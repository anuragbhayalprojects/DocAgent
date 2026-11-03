import React, { useState, useEffect } from 'react';
import {
  ExtractedContentResponse,
  ExtractedTableItem,
  BoundingBox,
  ExtractedPageContent,
  ExtractedBlockItem,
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
  const [activeMainTab, setActiveMainTab] = useState<'page' | 'sections' | 'tables' | 'raw'>('page');
  const [pageSubTab, setPageSubTab] = useState<'structured' | 'markdown'>('structured');
  const [rawTab, setRawTab] = useState<'markdown' | 'cdo'>('markdown');
  const [selectedTableIndex, setSelectedTableIndex] = useState<number>(0);
  const [searchFilter, setSearchFilter] = useState<string>('');
  const [copied, setCopied] = useState<boolean>(false);

  // Sync element selection from PDF crosshair click
  useEffect(() => {
    if (!selectedElementId || !content) return;
    if (selectedElementType === 'table') {
      const idx = content.tables.findIndex((t) => t.table_id === selectedElementId);
      if (idx !== -1) {
        setSelectedTableIndex(idx);
        const tbl = content.tables[idx];
        if (tbl.page_number && tbl.page_number !== currentPage) {
          onPageChange(tbl.page_number);
        }
      }
    } else if (selectedElementType === 'section') {
      const el = document.getElementById(`section-${selectedElementId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  }, [selectedElementId, selectedElementType, content, currentPage, onPageChange]);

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

  // Active page extraction data
  const activePage: ExtractedPageContent | undefined = content.pages?.find(
    (p) => p.page_number === currentPage
  );

  // Fallback for tables and sections on current page if pages array not present
  const currentPageTables: ExtractedTableItem[] =
    activePage?.tables || content.tables.filter((t) => t.page_number === currentPage);
  const currentPageSections =
    activePage?.sections || content.sections.filter((s) => s.page_number === currentPage);

  // Filtered lists for TOC and Table tabs
  const filteredSections = content.sections.filter(
    (s) =>
      s.title.toLowerCase().includes(searchFilter.toLowerCase()) ||
      s.content.toLowerCase().includes(searchFilter.toLowerCase())
  );

  const selectedTable: ExtractedTableItem | undefined = content.tables[selectedTableIndex];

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
            📑 All Sections ({content.sections.length})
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
            📊 All Tables ({content.tables.length})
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
        {(activeMainTab === 'sections' || activeMainTab === 'page') && (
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
        {/* TAB 1: SYNCHRONIZED PAGE VIEW */}
        {activeMainTab === 'page' && (
          <div className="flex-1 flex flex-col overflow-hidden">
            {/* Page Sub-Toolbar: Navigation & Stats */}
            <div className="px-4 py-2 bg-slate-850 border-b border-slate-750 flex items-center justify-between text-xs shrink-0">
              {/* Page Navigator */}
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

                <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-400 text-[10px] uppercase font-mono">
                  {activePage?.page_type || 'body'}
                </span>
              </div>

              {/* View mode toggle (Structured vs Page Markdown) */}
              <div className="flex items-center space-x-2">
                <div className="flex rounded bg-slate-900 p-0.5 border border-slate-700 text-[11px]">
                  <button
                    onClick={() => setPageSubTab('structured')}
                    className={`px-2 py-0.5 rounded transition-colors ${
                      pageSubTab === 'structured'
                        ? 'bg-indigo-600 text-white'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Structured
                  </button>
                  <button
                    onClick={() => setPageSubTab('markdown')}
                    className={`px-2 py-0.5 rounded transition-colors ${
                      pageSubTab === 'markdown'
                        ? 'bg-indigo-600 text-white'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    Markdown
                  </button>
                </div>
              </div>
            </div>

            {/* Page Content View */}
            {pageSubTab === 'structured' ? (
              <div className="flex-1 overflow-y-auto p-4 space-y-4">
                {/* 1. Page Tables (Demarcated & Reconstructed) */}
                {currentPageTables.length > 0 && (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between border-b border-slate-700 pb-1">
                      <h3 className="text-xs font-bold text-emerald-400 flex items-center space-x-1.5">
                        <span>📊</span>
                        <span>
                          Page Tables ({currentPageTables.length}{' '}
                          {currentPageTables.length === 1 ? 'table' : 'tables'} found)
                        </span>
                      </h3>
                    </div>

                    {currentPageTables.map((tbl, tblIdx) => (
                      <div
                        key={tbl.table_id || tblIdx}
                        className="rounded-lg border border-slate-700 bg-slate-950 p-3 shadow-md space-y-2"
                      >
                        {/* Table Header Bar */}
                        <div className="flex items-center justify-between">
                          <div className="flex items-center space-x-2">
                            <span className="text-xs font-bold text-slate-200">
                              Table {tblIdx + 1}
                            </span>
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                              {tbl.num_rows} rows × {tbl.num_cols} cols
                            </span>
                          </div>

                          <div className="flex items-center space-x-1.5">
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
                          </div>
                        </div>

                        {/* Interactive Table Grid */}
                        <div className="overflow-x-auto rounded border border-slate-800 max-h-72">
                          <table className="w-full text-xs text-left border-collapse">
                            {tbl.headers && tbl.headers.length > 0 && (
                              <thead className="sticky top-0 bg-slate-800 text-slate-200 font-semibold border-b border-slate-700">
                                <tr>
                                  {tbl.headers.map((h, i) => (
                                    <th
                                      key={i}
                                      className="px-2.5 py-1.5 border-r border-slate-700 last:border-r-0 whitespace-nowrap text-[11px]"
                                    >
                                      {h}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                            )}
                            <tbody className="divide-y divide-slate-800/80">
                              {tbl.rows.map((row, rIdx) => (
                                <tr key={rIdx} className="hover:bg-slate-900/70 transition-colors">
                                  {row.map((cell, cIdx) => (
                                    <td
                                      key={cIdx}
                                      className="px-2.5 py-1.5 border-r border-slate-800/80 last:border-r-0 text-slate-300 font-mono text-[11px] whitespace-pre"
                                    >
                                      {String(cell ?? '')}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {/* 2. Page Sections */}
                {currentPageSections.length > 0 && (
                  <div className="space-y-2">
                    <h3 className="text-xs font-bold text-indigo-400 flex items-center space-x-1.5 border-b border-slate-700 pb-1">
                      <span>📑</span>
                      <span>Page Sections ({currentPageSections.length})</span>
                    </h3>
                    {currentPageSections.map((sec, idx) => (
                      <div
                        key={sec.section_id || idx}
                        onClick={() => onNavigateToCitation(currentPage, sec.bounding_box)}
                        className="p-2.5 rounded-lg border border-slate-700/80 bg-slate-800/60 hover:border-indigo-500/70 cursor-pointer transition-colors space-y-1"
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-semibold text-indigo-200">
                            {sec.title}
                          </span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-700 text-slate-300">
                            H{sec.level}
                          </span>
                        </div>
                        {sec.content && (
                          <p className="text-xs text-slate-300 leading-relaxed whitespace-pre-wrap select-text">
                            {sec.content}
                          </p>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                {/* 3. Page Blocks & Text in Reading Order (Uncapped) */}
                {activePage && activePage.blocks && activePage.blocks.length > 0 && (
                  <div className="space-y-2">
                    <div className="flex items-center justify-between border-b border-slate-700 pb-1">
                      <h3 className="text-xs font-bold text-slate-300 flex items-center space-x-1.5">
                        <span>📝</span>
                        <span>Reading Order Content ({activePage.blocks.length} blocks)</span>
                      </h3>
                      <span className="text-[10px] text-slate-500">
                        Click block to highlight location in PDF
                      </span>
                    </div>

                    <div className="space-y-1.5">
                      {activePage.blocks
                        .filter((b) =>
                          searchFilter
                            ? b.text.toLowerCase().includes(searchFilter.toLowerCase())
                            : true
                        )
                        .map((blk: ExtractedBlockItem, bIdx: number) => (
                          <div
                            key={blk.block_id || bIdx}
                            onClick={() =>
                              blk.bounding_box &&
                              onNavigateToCitation(currentPage, {
                                ...blk.bounding_box,
                                label: `${blk.block_type.toUpperCase()} #${bIdx + 1}`,
                              })
                            }
                            className={`p-2 rounded border transition-colors ${
                              blk.bounding_box
                                ? 'cursor-pointer hover:border-indigo-500/60 hover:bg-slate-800/80 bg-slate-850/50 border-slate-800'
                                : 'bg-slate-850/30 border-slate-800/50'
                            }`}
                          >
                            <div className="flex items-center justify-between mb-1">
                              <span
                                className={`text-[9px] uppercase font-bold px-1.5 py-0.2 rounded ${
                                  blk.block_type === 'heading'
                                    ? 'bg-amber-950 text-amber-300 border border-amber-800'
                                    : blk.block_type === 'header' || blk.block_type === 'footer'
                                    ? 'bg-slate-800 text-slate-400'
                                    : 'bg-indigo-950 text-indigo-300 border border-indigo-900'
                                }`}
                              >
                                {blk.block_type}
                              </span>
                              {blk.bounding_box && (
                                <span className="text-[10px] text-slate-500 hover:text-indigo-400">
                                  Locate ↗
                                </span>
                              )}
                            </div>
                            <p className="text-xs text-slate-300 leading-relaxed select-text whitespace-pre-wrap">
                              {blk.text}
                            </p>
                          </div>
                        ))}
                    </div>
                  </div>
                )}

                {/* Empty State when no content found on this page */}
                {currentPageTables.length === 0 &&
                  currentPageSections.length === 0 &&
                  (!activePage || activePage.blocks.length === 0) && (
                    <div className="text-center py-12 text-slate-500 text-xs">
                      <p>No structured elements or text extracted on Page {currentPage}.</p>
                      <p className="text-[11px] mt-1 text-slate-600">
                        This page may contain graphical elements or non-text content.
                      </p>
                    </div>
                  )}
              </div>
            ) : (
              /* Page Markdown Sub-View */
              <div className="flex-1 flex flex-col overflow-hidden">
                <div className="flex items-center justify-between px-4 py-1.5 bg-slate-850 border-b border-slate-750 text-xs">
                  <span className="text-slate-400 text-[11px]">
                    Markdown Representation for Page {currentPage}
                  </span>
                  <button
                    onClick={() => handleCopy(activePage?.raw_markdown || '')}
                    className="px-2 py-0.5 bg-slate-700 hover:bg-slate-600 rounded text-slate-200 transition-colors text-[11px]"
                  >
                    {copied ? '✓ Copied!' : 'Copy Markdown'}
                  </button>
                </div>
                <div className="flex-1 overflow-auto p-4 bg-slate-950 font-mono text-xs leading-relaxed text-slate-300 whitespace-pre-wrap select-text">
                  {activePage?.raw_markdown || `# Page ${currentPage}\nNo markdown content available.`}
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 2: ALL SECTIONS (TOC) */}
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

        {/* TAB 3: ALL TABLES */}
        {activeMainTab === 'tables' && (
          <div className="flex-1 flex flex-col overflow-hidden p-4">
            {content.tables.length === 0 ? (
              <p className="text-slate-500 text-xs text-center py-8">No tables detected.</p>
            ) : (
              <>
                <div className="flex items-center justify-between mb-3 bg-slate-800 p-2.5 rounded-lg border border-slate-700">
                  <div className="flex items-center space-x-2">
                    <label className="text-xs text-slate-400">Select Table:</label>
                    <select
                      value={selectedTableIndex}
                      onChange={(e) => {
                        const idx = parseInt(e.target.value, 10);
                        setSelectedTableIndex(idx);
                        const tbl = content.tables[idx];
                        if (tbl && tbl.page_number) onPageChange(tbl.page_number);
                      }}
                      className="bg-slate-900 border border-slate-600 rounded text-xs px-2 py-1 text-slate-200"
                    >
                      {content.tables.map((tbl, idx) => (
                        <option key={tbl.table_id || idx} value={idx}>
                          Table {idx + 1} (Page {tbl.page_number}, {tbl.num_rows}×{tbl.num_cols})
                        </option>
                      ))}
                    </select>
                  </div>

                  {selectedTable && (
                    <div className="flex items-center space-x-2">
                      <button
                        onClick={() => {
                          onPageChange(selectedTable.page_number);
                          onNavigateToCitation(
                            selectedTable.page_number,
                            selectedTable.bounding_box
                          );
                        }}
                        className="px-2.5 py-1 text-xs rounded bg-indigo-600/80 hover:bg-indigo-600 text-white transition-colors"
                      >
                        Jump to Page {selectedTable.page_number} ↗
                      </button>
                      <button
                        onClick={() => handleExportCSV(selectedTable)}
                        className="px-2.5 py-1 text-xs rounded bg-slate-700 hover:bg-slate-600 text-slate-200 transition-colors"
                      >
                        Export CSV ⤓
                      </button>
                    </div>
                  )}
                </div>

                {selectedTable && (
                  <div className="flex-1 overflow-auto rounded border border-slate-700 bg-slate-950">
                    <table className="w-full text-xs text-left border-collapse">
                      {selectedTable.headers && selectedTable.headers.length > 0 && (
                        <thead className="sticky top-0 bg-slate-800 text-slate-300 font-semibold border-b border-slate-700">
                          <tr>
                            {selectedTable.headers.map((h, i) => (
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
                        {selectedTable.rows.map((row, rIdx) => (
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

        {/* TAB 4: DOCUMENT RAW VIEW */}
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
                  Raw Markdown ({content.raw_markdown.length} chars)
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
                      ? content.raw_markdown
                      : JSON.stringify(content.raw_json || {}, null, 2)
                  )
                }
                className="px-2 py-1 bg-slate-700 hover:bg-slate-600 rounded text-slate-200 transition-colors text-xs"
              >
                {copied ? '✓ Copied!' : 'Copy to Clipboard'}
              </button>
            </div>

            <div className="flex-1 overflow-auto p-4 bg-slate-950 font-mono text-xs leading-relaxed text-slate-300 whitespace-pre-wrap select-text">
              {rawTab === 'markdown'
                ? content.raw_markdown || 'No raw markdown available.'
                : JSON.stringify(content.raw_json || {}, null, 2)}
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
