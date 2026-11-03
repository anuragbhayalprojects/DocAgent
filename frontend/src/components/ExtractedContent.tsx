import React, { useState, useEffect } from 'react';
import { ExtractedContentResponse, ExtractedTableItem, BoundingBox } from '../types/api';

interface ExtractedContentProps {
  content: ExtractedContentResponse | null;
  loading: boolean;
  onNavigateToCitation: (page: number, bbox?: BoundingBox | null) => void;
  selectedElementId?: string | null;
  selectedElementType?: string | null;
}

export const ExtractedContent: React.FC<ExtractedContentProps> = ({
  content,
  loading,
  onNavigateToCitation,
  selectedElementId,
  selectedElementType,
}) => {
  const [activeMainTab, setActiveMainTab] = useState<'structured' | 'raw'>('structured');
  const [activeSubTab, setActiveSubTab] = useState<'sections' | 'tables'>('sections');
  const [rawTab, setRawTab] = useState<'markdown' | 'cdo'>('markdown');
  const [selectedTableIndex, setSelectedTableIndex] = useState<number>(0);
  const [searchFilter, setSearchFilter] = useState<string>('');
  const [copied, setCopied] = useState<boolean>(false);

  useEffect(() => {
    if (!selectedElementId || !content) return;
    if (selectedElementType === 'table') {
      setActiveMainTab('structured');
      setActiveSubTab('tables');
      const idx = content.tables.findIndex((t) => t.table_id === selectedElementId);
      if (idx !== -1) {
        setSelectedTableIndex(idx);
      }
    } else if (selectedElementType === 'section') {
      setActiveMainTab('structured');
      setActiveSubTab('sections');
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
      rows.map((row) => row.map((cell) => `"${String(cell ?? '').replace(/"/g, '""')}"`).join(',')).join('\n');
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement('a');
    link.setAttribute('href', encodedUri);
    link.setAttribute('download', `${table.table_id || 'table'}_page${table.page_number}.csv`);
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
      <div className="flex items-center justify-between px-4 py-2 bg-slate-800 border-b border-slate-700">
        <div className="flex space-x-2">
          <button
            onClick={() => setActiveMainTab('structured')}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              activeMainTab === 'structured'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700'
            }`}
          >
            Structured View ({content.sections.length} Secs, {content.tables.length} Tables)
          </button>
          <button
            onClick={() => setActiveMainTab('raw')}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              activeMainTab === 'raw'
                ? 'bg-indigo-600 text-white shadow'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-700'
            }`}
          >
            Raw View (Markdown / CDO JSON)
          </button>
        </div>

        {/* Search / Filter in Structured View */}
        {activeMainTab === 'structured' && activeSubTab === 'sections' && (
          <input
            type="text"
            placeholder="Search sections..."
            value={searchFilter}
            onChange={(e) => setSearchFilter(e.target.value)}
            className="text-xs bg-slate-900 border border-slate-600 rounded px-2 py-1 text-slate-200 placeholder-slate-500 w-44"
          />
        )}
      </div>

      {/* Main Tab Content */}
      <div className="flex-1 overflow-hidden flex flex-col">
        {activeMainTab === 'structured' ? (
          <div className="flex-1 flex flex-col overflow-hidden">
            {/* Subtabs for Structured: Sections vs Tables */}
            <div className="flex space-x-1 px-4 py-1.5 bg-slate-850 border-b border-slate-750 text-xs">
              <button
                onClick={() => setActiveSubTab('sections')}
                className={`px-2.5 py-1 rounded transition-colors ${
                  activeSubTab === 'sections'
                    ? 'bg-slate-700 text-indigo-300 font-semibold'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                📑 Sections ({filteredSections.length})
              </button>
              <button
                onClick={() => setActiveSubTab('tables')}
                className={`px-2.5 py-1 rounded transition-colors ${
                  activeSubTab === 'tables'
                    ? 'bg-slate-700 text-indigo-300 font-semibold'
                    : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                📊 Tables ({content.tables.length})
              </button>
            </div>

            {/* Subtab Viewports */}
            {activeSubTab === 'sections' ? (
              <div className="flex-1 overflow-y-auto p-4 space-y-3">
                {filteredSections.length === 0 ? (
                  <p className="text-slate-500 text-xs text-center py-8">
                    No matching sections found.
                  </p>
                ) : (
                  filteredSections.map((sec, idx) => {
                    const isSelected = selectedElementId === sec.section_id;
                    return (
                      <div
                        key={sec.section_id || idx}
                        id={`section-${sec.section_id}`}
                        onClick={() => onNavigateToCitation(sec.page_number, sec.bounding_box)}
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
                          <p className="text-xs text-slate-400 line-clamp-3 leading-relaxed">
                            {sec.content}
                          </p>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            ) : (
              <div className="flex-1 flex flex-col overflow-hidden p-4">
                {content.tables.length === 0 ? (
                  <p className="text-slate-500 text-xs text-center py-8">No tables detected.</p>
                ) : (
                  <>
                    {/* Table Selector Header */}
                    <div className="flex items-center justify-between mb-3 bg-slate-800 p-2.5 rounded-lg border border-slate-700">
                      <div className="flex items-center space-x-2">
                        <label className="text-xs text-slate-400">Select Table:</label>
                        <select
                          value={selectedTableIndex}
                          onChange={(e) => setSelectedTableIndex(parseInt(e.target.value, 10))}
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
                            onClick={() => onNavigateToCitation(selectedTable.page_number, selectedTable.bounding_box)}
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

                    {/* Interactive Table Grid */}
                    {selectedTable && (
                      <div className="flex-1 overflow-auto rounded border border-slate-700 bg-slate-950">
                        <table className="w-full text-xs text-left border-collapse">
                          {selectedTable.headers && selectedTable.headers.length > 0 && (
                            <thead className="sticky top-0 bg-slate-800 text-slate-300 font-semibold border-b border-slate-700">
                              <tr>
                                {selectedTable.headers.map((h, i) => (
                                  <th key={i} className="px-3 py-2 border-r border-slate-700 last:border-r-0">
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
                                    className="px-3 py-1.5 border-r border-slate-800/80 last:border-r-0 text-slate-300 font-mono text-[11px]"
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
          </div>
        ) : (
          /* Raw View Tab (Markdown & CDO JSON) */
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
                className="px-2 py-1 bg-slate-700 hover:bg-slate-600 rounded text-slate-200 transition-colors"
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
