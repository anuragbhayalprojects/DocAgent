import React, { useState, useEffect, useRef } from 'react';
import { BoundingBox, LayoutRegionItem, RulingLineItem } from '../types/api';

interface PDFViewerProps {
  documentId: string;
  currentPage: number;
  totalPages: number;
  onPageChange: (newPage: number) => void;
  activeHighlight?: BoundingBox | null;
  onClearHighlight?: () => void;
  onPageClick?: (pageNumber: number, xPct: number, yPct: number) => void;
  layoutRegions?: LayoutRegionItem[];
  rulingLines?: RulingLineItem[];
  onSelectRegion?: (region: LayoutRegionItem) => void;
}

function getRegionColorClass(type: string): string {
  const t = type.toLowerCase();
  if (t === 'table') {
    return 'border-emerald-500 bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-400/40 hover:bg-emerald-500/35';
  }
  if (t === 'heading' || t === 'title' || t === 'section_heading') {
    return 'border-amber-500 bg-amber-500/20 text-amber-300 ring-1 ring-amber-400/40 hover:bg-amber-500/35';
  }
  if (t === 'paragraph' || t === 'body_text' || t === 'text') {
    return 'border-indigo-400 bg-indigo-500/15 text-indigo-200 ring-1 ring-indigo-400/40 hover:bg-indigo-500/30';
  }
  if (t === 'header' || t === 'footer' || t === 'page_number') {
    return 'border-purple-400 bg-purple-500/20 text-purple-300 ring-1 ring-purple-400/40 hover:bg-purple-500/35';
  }
  if (t === 'signature' || t === 'signature_block') {
    return 'border-rose-400 bg-rose-500/25 text-rose-300 ring-1 ring-rose-400/40 hover:bg-rose-500/40';
  }
  if (t === 'list' || t === 'list_item') {
    return 'border-teal-400 bg-teal-500/15 text-teal-300 ring-1 ring-teal-400/40 hover:bg-teal-500/30';
  }
  if (t === 'caption' || t === 'footnote') {
    return 'border-cyan-400 bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-400/40 hover:bg-cyan-500/35';
  }
  return 'border-slate-400 bg-slate-500/15 text-slate-200 ring-1 ring-slate-400/40 hover:bg-slate-500/30';
}

export const PDFViewer: React.FC<PDFViewerProps> = ({
  documentId,
  currentPage,
  totalPages,
  onPageChange,
  activeHighlight,
  onClearHighlight,
  onPageClick,
  layoutRegions = [],
  rulingLines = [],
  onSelectRegion,
}) => {
  const [zoom, setZoom] = useState<number>(1.0);
  const [loading, setLoading] = useState<boolean>(false);
  const [imageError, setImageError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<'rendered' | 'overlay' | 'native'>('rendered');
  const [hoveredRegion, setHoveredRegion] = useState<LayoutRegionItem | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const imageUrl = `/api/v1/documents/${documentId}/pages/${currentPage}/render?dpi=150`;
  const pdfUrl = `/api/v1/documents/${documentId}/pdf#page=${currentPage}`;

  useEffect(() => {
    setLoading(true);
    setImageError(null);
    setHoveredRegion(null);
  }, [documentId, currentPage]);

  const handlePrev = () => {
    if (currentPage > 1) {
      onPageChange(currentPage - 1);
    }
  };

  const handleNext = () => {
    if (currentPage < totalPages) {
      onPageChange(currentPage + 1);
    }
  };

  const handleZoomIn = () => setZoom((z) => Math.min(2.5, z + 0.25));
  const handleZoomOut = () => setZoom((z) => Math.max(0.5, z - 0.25));
  const handleResetZoom = () => setZoom(1.0);

  if (!documentId) {
    return (
      <div className="flex flex-col h-full bg-slate-900 border-r border-slate-700 items-center justify-center p-8 text-slate-400 select-none">
        <div className="text-4xl mb-3 text-slate-600">📄</div>
        <p className="font-medium text-slate-300">No document selected</p>
        <p className="text-xs text-slate-500 mt-1 text-center max-w-xs">
          Select a document from the library or upload a PDF to inspect its rendered pages, layout regions, and citations.
        </p>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full bg-slate-900 border-r border-slate-700 select-none">
      {/* Viewer Header Toolbar */}
      <div className="flex items-center justify-between px-3 py-2 bg-slate-800 border-b border-slate-700 text-xs text-slate-200">
        <div className="flex items-center space-x-2">
          <span className="font-semibold text-slate-300">Original Document</span>
          <span className="px-2 py-0.5 rounded bg-slate-700 text-slate-400">
            Page {currentPage} of {totalPages || 1}
          </span>
          {/* Mode Switcher */}
          <div className="flex rounded bg-slate-900 p-0.5 border border-slate-700">
            <button
              onClick={() => setViewMode('rendered')}
              className={`px-2 py-0.5 rounded text-[11px] font-medium transition-colors ${
                viewMode === 'rendered'
                  ? 'bg-indigo-600 text-white shadow'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
              title="Interactive Rendered Page with Citation Overlays"
            >
              🖼 Rendered
            </button>
            <button
              onClick={() => setViewMode('overlay')}
              className={`px-2 py-0.5 rounded text-[11px] font-medium transition-colors ${
                viewMode === 'overlay'
                  ? 'bg-indigo-600 text-white shadow'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
              title="Visual Layout & Structural Bounding Boxes Overlay"
            >
              📐 Layout Overlay
            </button>
            <button
              onClick={() => setViewMode('native')}
              className={`px-2 py-0.5 rounded text-[11px] font-medium transition-colors ${
                viewMode === 'native'
                  ? 'bg-indigo-600 text-white shadow'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
              title="Native Browser PDF Viewer"
            >
              📄 Native PDF
            </button>
          </div>
        </div>

        {/* Page Navigation */}
        <div className="flex items-center space-x-1">
          <button
            onClick={handlePrev}
            disabled={currentPage <= 1}
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 transition-colors"
            title="Previous Page"
          >
            ◀ Prev
          </button>
          <input
            type="number"
            min={1}
            max={totalPages || 1}
            value={currentPage}
            onChange={(e) => {
              const p = parseInt(e.target.value, 10);
              if (p >= 1 && p <= totalPages) onPageChange(p);
            }}
            className="w-12 text-center bg-slate-900 border border-slate-600 rounded px-1 py-0.5 text-slate-100"
          />
          <button
            onClick={handleNext}
            disabled={currentPage >= totalPages}
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 disabled:opacity-40 transition-colors"
            title="Next Page"
          >
            Next ▶
          </button>
        </div>

        {/* View Controls & Open In New Tab */}
        <div className="flex items-center space-x-1.5">
          {viewMode !== 'native' && (
            <>
              <button
                onClick={handleZoomOut}
                className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 transition-colors"
                title="Zoom Out"
              >
                −
              </button>
              <span className="w-10 text-center text-slate-300 text-[11px]">
                {Math.round(zoom * 100)}%
              </span>
              <button
                onClick={handleZoomIn}
                className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 transition-colors"
                title="Zoom In"
              >
                +
              </button>
              <button
                onClick={handleResetZoom}
                className="px-1.5 py-1 rounded bg-slate-700 hover:bg-slate-600 transition-colors text-slate-400 hover:text-white text-[11px]"
                title="Reset Zoom"
              >
                Fit
              </button>
            </>
          )}

          <a
            href={`/api/v1/documents/${documentId}/pdf`}
            target="_blank"
            rel="noopener noreferrer"
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 text-indigo-300 hover:text-indigo-200 transition-colors text-[11px] font-medium"
            title="Open raw PDF in new browser tab"
          >
            PDF ↗
          </a>
        </div>
      </div>

      {/* Overlay Legend Bar (Visible in Layout Overlay mode) */}
      {viewMode === 'overlay' && (
        <div className="px-3 py-1 bg-slate-850 border-b border-slate-750 flex items-center justify-between text-[10px] text-slate-300 overflow-x-auto">
          <div className="flex items-center space-x-2 shrink-0">
            <span className="text-slate-400 font-semibold">Overlay:</span>
            <span className="flex items-center space-x-1">
              <span className="w-2.5 h-2.5 rounded-sm bg-emerald-500/40 border border-emerald-500"></span>
              <span>Table</span>
            </span>
            <span className="flex items-center space-x-1">
              <span className="w-2.5 h-2.5 rounded-sm bg-amber-500/40 border border-amber-500"></span>
              <span>Heading</span>
            </span>
            <span className="flex items-center space-x-1">
              <span className="w-2.5 h-2.5 rounded-sm bg-indigo-500/40 border border-indigo-400"></span>
              <span>Paragraph</span>
            </span>
            <span className="flex items-center space-x-1">
              <span className="w-2.5 h-2.5 rounded-sm bg-purple-500/40 border border-purple-400"></span>
              <span>Header/Footer</span>
            </span>
            <span className="flex items-center space-x-1">
              <span className="w-2.5 h-2.5 rounded-sm bg-rose-500/40 border border-rose-400"></span>
              <span>Signature</span>
            </span>
            <span className="flex items-center space-x-1">
              <span className="w-2.5 h-2.5 rounded-sm bg-teal-500/40 border border-teal-400"></span>
              <span>List</span>
            </span>
            <span className="flex items-center space-x-1">
              <span className="w-2.5 h-2.5 rounded-sm bg-cyan-500/40 border border-cyan-400"></span>
              <span>Caption/Note</span>
            </span>
          </div>

          <div className="flex items-center space-x-2 shrink-0 ml-3 text-slate-400">
            <span>{layoutRegions.length} regions</span>
            {rulingLines.length > 0 && <span>• {rulingLines.length} ruling lines</span>}
          </div>
        </div>
      )}

      {/* Document Viewport with Bounding Box Overlay or Native Embed */}
      <div
        ref={containerRef}
        className="flex-1 overflow-auto flex justify-center items-start bg-slate-950 relative"
      >
        {viewMode === 'native' ? (
          <iframe
            key={`${documentId}_p${currentPage}`}
            src={pdfUrl}
            className="w-full h-full border-0 bg-white"
            title={`Document ${documentId} Page ${currentPage}`}
          />
        ) : (
          <div className="p-4 flex justify-center items-start w-full min-h-full">
            {loading && (
              <div className="absolute inset-0 flex items-center justify-center bg-slate-950/60 z-20">
                <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-indigo-400"></div>
              </div>
            )}

            {imageError ? (
              <div className="p-8 text-center text-rose-400">
                <p className="font-semibold">Failed to render page image</p>
                <p className="text-xs text-slate-500 mt-1 mb-4">{imageError}</p>
                <button
                  onClick={() => setViewMode('native')}
                  className="px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium"
                >
                  Switch to Native PDF View
                </button>
              </div>
            ) : (
              <div
                className="relative shadow-2xl transition-transform duration-150 origin-top bg-white rounded cursor-crosshair"
                style={{ transform: `scale(${zoom})` }}
                onClick={(e) => {
                  const rect = e.currentTarget.getBoundingClientRect();
                  const clickX = e.clientX - rect.left;
                  const clickY = e.clientY - rect.top;
                  const xPct = Math.max(0, Math.min(100, (clickX / rect.width) * 100));
                  const yPct = Math.max(0, Math.min(100, (clickY / rect.height) * 100));
                  onPageClick?.(currentPage, xPct, yPct);
                }}
              >
                <img
                  src={imageUrl}
                  alt={`Page ${currentPage}`}
                  onLoad={() => setLoading(false)}
                  onError={() => {
                    setLoading(false);
                    setImageError('Page render request failed');
                  }}
                  className="max-w-none block pointer-events-none rounded"
                />

                {/* Vector Ruling Lines (Visible in Layout Overlay Mode) */}
                {viewMode === 'overlay' &&
                  rulingLines.map((line) => {
                    const isHoriz = line.orientation === 'horizontal';
                    const left = line.bbox.left_pct ?? 0;
                    const top = line.bbox.top_pct ?? 0;
                    const width = Math.max(line.bbox.width_pct ?? 0, 0.3);
                    const height = Math.max(line.bbox.height_pct ?? 0, 0.3);
                    return (
                      <div
                        key={line.line_id}
                        className={`absolute pointer-events-none z-10 ${
                          isHoriz ? 'border-t-2 border-cyan-400/80 shadow-sm' : 'border-l-2 border-cyan-400/80 shadow-sm'
                        }`}
                        style={{
                          left: `${left}%`,
                          top: `${top}%`,
                          width: `${width}%`,
                          height: `${height}%`,
                        }}
                      />
                    );
                  })}

                {/* Structural Layout Regions (Visible in Layout Overlay Mode) */}
                {viewMode === 'overlay' &&
                  layoutRegions.map((region) => {
                    const colorClass = getRegionColorClass(region.region_type);
                    const isHovered = hoveredRegion?.region_id === region.region_id;
                    const left = region.bbox.left_pct ?? 0;
                    const top = region.bbox.top_pct ?? 0;
                    const width = Math.max(region.bbox.width_pct ?? 0, 1);
                    const height = Math.max(region.bbox.height_pct ?? 0, 1);
                    return (
                      <div
                        key={region.region_id}
                        className={`absolute border-2 rounded transition-all cursor-pointer z-15 group ${colorClass} ${
                          isHovered ? 'ring-2 ring-white shadow-lg' : ''
                        }`}
                        style={{
                          left: `${left}%`,
                          top: `${top}%`,
                          width: `${width}%`,
                          height: `${height}%`,
                        }}
                        onMouseEnter={() => setHoveredRegion(region)}
                        onMouseLeave={() => setHoveredRegion(null)}
                        onClick={(e) => {
                          e.stopPropagation();
                          onSelectRegion?.(region);
                          const midX = left + width / 2;
                          const midY = top + height / 2;
                          onPageClick?.(currentPage, midX, midY);
                        }}
                        title={`${region.region_type.toUpperCase()} #${region.reading_order} (${(
                          region.confidence * 100
                        ).toFixed(0)}%)`}
                      >
                        {/* Hover badge with region type & reading order */}
                        <div className="absolute -top-5 left-0 hidden group-hover:flex items-center space-x-1 px-1.5 py-0.5 rounded text-[9px] font-bold z-30 shadow bg-slate-900 border border-slate-700 whitespace-nowrap text-white">
                          <span className="uppercase text-amber-300">{region.region_type}</span>
                          <span className="text-slate-400 font-mono">#{region.reading_order}</span>
                          <span className="text-emerald-400">
                            {(region.confidence * 100).toFixed(0)}%
                          </span>
                        </div>
                      </div>
                    );
                  })}

                {/* Active Citation Highlight */}
                {activeHighlight && (
                  <div
                    className="absolute border-2 border-amber-400 bg-amber-400/25 rounded pointer-events-auto transition-all duration-300 animate-pulse shadow-lg ring-2 ring-amber-300/50 z-30"
                    style={{
                      left: `${activeHighlight.left_pct ?? 0}%`,
                      top: `${activeHighlight.top_pct ?? 0}%`,
                      width: `${activeHighlight.width_pct ?? 100}%`,
                      height: `${activeHighlight.height_pct ?? 5}%`,
                    }}
                    onClick={onClearHighlight}
                    title="Active Citation Highlight (Click to clear)"
                  >
                    <span className="absolute -top-5 left-0 bg-amber-500 text-slate-900 text-[10px] font-bold px-1.5 py-0.5 rounded shadow whitespace-nowrap">
                      {activeHighlight.label || 'Evidence Citation'}
                    </span>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
};
