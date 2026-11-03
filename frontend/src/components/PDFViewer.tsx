import React, { useState, useEffect, useRef } from 'react';
import { BoundingBox } from '../types/api';

interface PDFViewerProps {
  documentId: string;
  currentPage: number;
  totalPages: number;
  onPageChange: (newPage: number) => void;
  activeHighlight?: BoundingBox | null;
  onClearHighlight?: () => void;
  onPageClick?: (pageNumber: number, xPct: number, yPct: number) => void;
}

export const PDFViewer: React.FC<PDFViewerProps> = ({
  documentId,
  currentPage,
  totalPages,
  onPageChange,
  activeHighlight,
  onClearHighlight,
  onPageClick,
}) => {
  const [zoom, setZoom] = useState<number>(1.0);
  const [loading, setLoading] = useState<boolean>(false);
  const [imageError, setImageError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const imageUrl = `/api/v1/documents/${documentId}/pages/${currentPage}/render?dpi=150`;

  useEffect(() => {
    setLoading(true);
    setImageError(null);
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

  return (
    <div className="flex flex-col h-full bg-slate-900 border-r border-slate-700 select-none">
      {/* Viewer Header Toolbar */}
      <div className="flex items-center justify-between px-4 py-2 bg-slate-800 border-b border-slate-700 text-xs text-slate-200">
        <div className="flex items-center space-x-2">
          <span className="font-semibold text-slate-300">Original Document</span>
          <span className="px-2 py-0.5 rounded bg-slate-700 text-slate-400">
            Page {currentPage} of {totalPages || 1}
          </span>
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

        {/* Zoom Controls */}
        <div className="flex items-center space-x-1">
          <button
            onClick={handleZoomOut}
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 transition-colors"
            title="Zoom Out"
          >
            −
          </button>
          <span className="w-12 text-center text-slate-300">{Math.round(zoom * 100)}%</span>
          <button
            onClick={handleZoomIn}
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 transition-colors"
            title="Zoom In"
          >
            +
          </button>
          <button
            onClick={handleResetZoom}
            className="px-2 py-1 rounded bg-slate-700 hover:bg-slate-600 transition-colors text-slate-400 hover:text-white"
            title="Reset Zoom"
          >
            Fit
          </button>
        </div>
      </div>

      {/* Document Viewport with Bounding Box Overlay */}
      <div
        ref={containerRef}
        className="flex-1 overflow-auto p-4 flex justify-center items-start bg-slate-950 relative"
      >
        {loading && (
          <div className="absolute inset-0 flex items-center justify-center bg-slate-950/60 z-20">
            <div className="animate-spin rounded-full h-8 w-8 border-b-2 border-indigo-400"></div>
          </div>
        )}

        {imageError ? (
          <div className="p-8 text-center text-rose-400">
            <p className="font-semibold">Failed to render page image</p>
            <p className="text-xs text-slate-500 mt-1">{imageError}</p>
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

            {/* Coordinate Overlay */}
            {activeHighlight && (
              <div
                className="absolute border-2 border-amber-400 bg-amber-400/25 rounded pointer-events-auto transition-all duration-300 animate-pulse shadow-lg ring-2 ring-amber-300/50"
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
    </div>
  );
};
