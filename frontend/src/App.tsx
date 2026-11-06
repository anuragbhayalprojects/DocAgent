import React, { useState, useEffect, useRef } from 'react';
import { PDFViewer } from './components/PDFViewer';
import { ExtractedContent } from './components/ExtractedContent';
import { ChatBot } from './components/ChatBot';
import {
  DocumentMetadataResponse,
  ExtractedContentResponse,
  BoundingBox,
  DocumentUploadResponse,
  DocumentResolveElementResponse,
  ModelListResponse,
} from './types/api';

const PRELOADED_DOCUMENTS = [
  {
    id: 'doc_0e13ec139c01cccf',
    name: 'Jio Platforms Limited FY 2025-26 Financial Statements',
    pages: 51,
    domain: 'Financial / Annual Report',
  },
  {
    id: 'doc_b94e6b7d7915f5ef',
    name: "Startup India Founders' Shareholders' Agreement",
    pages: 13,
    domain: 'Legal / Contract',
  },
];

export const App: React.FC = () => {
  const [activeDocId, setActiveDocId] = useState<string>(PRELOADED_DOCUMENTS[0].id);
  const [metadata, setMetadata] = useState<DocumentMetadataResponse | null>(null);
  const [extractedContent, setExtractedContent] = useState<ExtractedContentResponse | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [activeHighlight, setActiveHighlight] = useState<BoundingBox | null>(null);
  const [selectedElementId, setSelectedElementId] = useState<string | null>(null);
  const [selectedElementType, setSelectedElementType] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [documentList, setDocumentList] = useState(PRELOADED_DOCUMENTS);

  const [splitRatio, setSplitRatio] = useState<number>(50); // percentage for left pane
  const [bottomHeight, setBottomHeight] = useState<number>(260); // px for chatbot
  const [resolveNotice, setResolveNotice] = useState<{
    message: string;
    type: 'info' | 'warning' | 'error';
  } | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const mainContainerRef = useRef<HTMLDivElement>(null);
  const topSplitRef = useRef<HTMLDivElement>(null);
  const isDraggingH = useRef(false);
  const isDraggingV = useRef(false);

  const [modelInfo, setModelInfo] = useState<ModelListResponse | null>(null);
  const [isSwitchingProfile, setIsSwitchingProfile] = useState<boolean>(false);

  // Auto-dismiss resolution notice
  useEffect(() => {
    if (!resolveNotice) return;
    const timer = setTimeout(() => setResolveNotice(null), 3500);
    return () => clearTimeout(timer);
  }, [resolveNotice]);

  // Fetch model inventory & active profile
  useEffect(() => {
    fetch('/api/v1/models')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data) setModelInfo(data);
      })
      .catch((err) => console.debug('Failed to fetch models:', err));
  }, []);

  const handleProfileSwitch = async (profileId: string) => {
    setIsSwitchingProfile(true);
    try {
      const res = await fetch('/api/v1/models/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile_id: profileId }),
      });
      if (res.ok) {
        const updated = await fetch('/api/v1/models');
        if (updated.ok) {
          setModelInfo(await updated.json());
        }
        setResolveNotice({
          type: 'info',
          message: `Switched AI Profile to '${profileId}'`,
        });
      }
    } catch (e) {
      console.error('Failed to switch model profile:', e);
    } finally {
      setIsSwitchingProfile(false);
    }
  };

  // Horizontal pane resizing
  const startHorizontalDrag = (e: React.MouseEvent) => {
    e.preventDefault();
    isDraggingH.current = true;
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';

    const handleMouseMove = (ev: MouseEvent) => {
      if (!isDraggingH.current || !topSplitRef.current) return;
      const rect = topSplitRef.current.getBoundingClientRect();
      const newRatio = ((ev.clientX - rect.left) / rect.width) * 100;
      setSplitRatio(Math.max(20, Math.min(80, newRatio)));
    };

    const handleMouseUp = () => {
      isDraggingH.current = false;
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
      window.removeEventListener('mousemove', handleMouseMove);
      window.removeEventListener('mouseup', handleMouseUp);
    };

    window.addEventListener('mousemove', handleMouseMove);
    window.addEventListener('mouseup', handleMouseUp);
  };

  // Vertical pane resizing
  const startVerticalDrag = (e: React.MouseEvent) => {
    e.preventDefault();
    isDraggingV.current = true;
    document.body.style.cursor = 'row-resize';
    document.body.style.userSelect = 'none';

    const handleMouseMove = (ev: MouseEvent) => {
      if (!isDraggingV.current || !mainContainerRef.current) return;
      const rect = mainContainerRef.current.getBoundingClientRect();
      const newHeight = rect.bottom - ev.clientY;
      setBottomHeight(Math.max(140, Math.min(520, newHeight)));
    };

    const handleMouseUp = () => {
      isDraggingV.current = false;
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
      window.removeEventListener('mousemove', handleMouseMove);
      window.removeEventListener('mouseup', handleMouseUp);
    };

    window.addEventListener('mousemove', handleMouseMove);
    window.addEventListener('mouseup', handleMouseUp);
  };

  // Load document metadata and extracted content whenever activeDocId changes
  useEffect(() => {
    if (!activeDocId) return;

    let isMounted = true;
    setIsLoading(true);
    setCurrentPage(1);
    setActiveHighlight(null);
    setSelectedElementId(null);
    setSelectedElementType(null);

    Promise.all([
      fetch(`/api/v1/documents/${activeDocId}/metadata`).then((r) => r.json()),
      fetch(`/api/v1/documents/${activeDocId}/extracted`).then((r) => r.json()),
    ])
      .then(([metaData, extData]: [DocumentMetadataResponse, ExtractedContentResponse]) => {
        if (!isMounted) return;
        setMetadata(metaData);
        setExtractedContent(extData);
      })
      .catch((err) => {
        console.error('Failed to load document data:', err);
      })
      .finally(() => {
        if (isMounted) setIsLoading(false);
      });

    return () => {
      isMounted = false;
    };
  }, [activeDocId]);

  // Handle bidirectional navigation from ChatBot or ExtractedContent
  const handleNavigateToCitation = (page: number, bbox?: BoundingBox | null) => {
    setCurrentPage(page);
    if (bbox) {
      setActiveHighlight(bbox);
    } else {
      setActiveHighlight(null);
    }
  };

  // Active page extraction data
  const activePage = extractedContent?.pages?.find((p) => p.page_number === currentPage);

  // Direction B: Original PDF -> Extracted Content resolution
  const handlePageElementClick = async (page: number, xPct: number, yPct: number) => {
    try {
      const res = await fetch(
        `/api/v1/documents/${activeDocId}/resolve?page=${page}&x_pct=${xPct}&y_pct=${yPct}`
      );
      if (!res.ok) return;
      const data: DocumentResolveElementResponse = await res.json();
      if (data.resolved) {
        let label = 'Evidence Citation';
        if (data.element_type === 'table_cell' && data.cell) {
          label = `Cell [R${data.cell.row}, C${data.cell.col}]`;
        } else if (data.element_type === 'table') {
          label = 'Table Element';
        } else if (data.element_type === 'section') {
          label = 'Document Section';
        } else if (data.element_type === 'text_block') {
          label = 'Text Block';
        }

        if (data.bounding_box) {
          setActiveHighlight({ ...data.bounding_box, label });
        }
        setSelectedElementId(data.element_id || null);
        setSelectedElementType(data.element_type || null);

        if (data.is_ambiguous) {
          setResolveNotice({
            type: 'warning',
            message: `Ambiguous coordinate (${data.candidates_count} elements). Selected: ${data.element_type}`,
          });
        } else if (data.element_type === 'table_cell') {
          setResolveNotice({
            type: 'info',
            message: `Matched ${label}: "${data.cell?.text?.slice(0, 35) || ''}"`,
          });
        } else {
          setResolveNotice({
            type: 'info',
            message: `Matched ${data.element_type}: "${data.title_or_preview?.slice(0, 35) || ''}"`,
          });
        }
      } else {
        setActiveHighlight(null);
        setSelectedElementId(null);
        setSelectedElementType(null);
        setResolveNotice({
          type: 'warning',
          message: `No extracted element at coordinate (X: ${Math.round(xPct)}%, Y: ${Math.round(yPct)}%)`,
        });
      }
    } catch (e) {
      console.error('Failed to resolve clicked element:', e);
    }
  };

  // Handle PDF file upload
  const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    setIsUploading(true);
    try {
      const arrayBuffer = await file.arrayBuffer();
      const res = await fetch(`/api/v1/documents/upload?filename=${encodeURIComponent(file.name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/pdf' },
        body: arrayBuffer,
      });

      if (!res.ok) {
        throw new Error(`Upload failed with status ${res.status}`);
      }

      const data: DocumentUploadResponse = await res.json();

      const newDoc = {
        id: data.document_id,
        name: data.filename,
        pages: data.page_count,
        domain: 'Custom Upload',
      };

      setDocumentList((prev) => [newDoc, ...prev]);
      setActiveDocId(data.document_id);
    } catch (err: any) {
      alert(`Upload error: ${err.message || 'Failed to upload document'}`);
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  return (
    <div className="flex flex-col h-screen w-screen bg-slate-950 font-sans text-slate-100 overflow-hidden">
      {/* Top Application Header */}
      <header className="h-14 bg-slate-900 border-b border-slate-800 px-4 flex items-center justify-between shrink-0">
        <div className="flex items-center space-x-3">
          <div className="h-8 w-8 rounded-lg bg-indigo-600 flex items-center justify-center font-bold text-white shadow-md">
            DA
          </div>
          <div>
            <h1 className="text-sm font-bold text-white tracking-wide">DocAgent</h1>
            <p className="text-[10px] text-slate-400">Autonomous Local-First Document Intelligence</p>
          </div>
        </div>

        {/* Document Switcher & Upload */}
        <div className="flex items-center space-x-3">
          <div className="flex items-center space-x-2 bg-slate-850 border border-slate-750 px-2 py-1 rounded-lg">
            <label className="text-xs text-slate-400 font-medium">Document:</label>
            <select
              value={activeDocId}
              onChange={(e) => setActiveDocId(e.target.value)}
              className="bg-slate-900 border border-slate-700 rounded text-xs px-2 py-1 text-slate-200 focus:outline-none"
            >
              {documentList.map((doc) => (
                <option key={doc.id} value={doc.id}>
                  {doc.name} ({doc.pages} pages)
                </option>
              ))}
            </select>
          </div>

          <button
            onClick={() => fileInputRef.current?.click()}
            disabled={isUploading}
            className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white transition-colors shadow-sm"
          >
            {isUploading ? (
              <>
                <div className="animate-spin rounded-full h-3 w-3 border-b-2 border-white"></div>
                <span>Processing...</span>
              </>
            ) : (
              <>
                <span>Upload PDF</span>
                <span>↑</span>
              </>
            )}
          </button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleFileUpload}
            className="hidden"
          />

          {/* AI Profile Selector & Model State */}
          <div className="flex items-center space-x-2 bg-slate-850 border border-slate-750 px-2 py-1 rounded-lg">
            <label className="text-xs text-slate-400 font-medium">AI Profile:</label>
            <select
              value={modelInfo?.active_profile || 'local_balanced'}
              onChange={(e) => handleProfileSwitch(e.target.value)}
              disabled={isSwitchingProfile}
              className="bg-slate-900 border border-slate-700 rounded text-xs px-2 py-1 text-slate-200 focus:outline-none"
            >
              <option value="local_balanced">Balanced (Qwen 7B)</option>
              <option value="local_lightweight">Lightweight (Qwen 3B)</option>
              <option value="local_multimodal">Multimodal (Gemma 4B)</option>
            </select>
            <span className="text-[11px] px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-300 font-mono">
              {modelInfo?.primary_llm?.replace(':latest', '') || 'qwen2.5:7b-instruct'}
            </span>
          </div>
        </div>

        {/* Metadata Badges */}
        <div className="flex items-center space-x-2 text-xs">
          <span className="px-2 py-0.5 rounded bg-slate-850 border border-slate-750 text-slate-300">
            Modality: <strong className="text-indigo-300">{metadata?.modality || 'Digital'}</strong>
          </span>
          <span className="px-2 py-0.5 rounded bg-emerald-950/80 border border-emerald-800 text-emerald-300">
            ✓ CDO Validated
          </span>
        </div>
      </header>

      {/* Direction B Visual Feedback Banner */}
      {resolveNotice && (
        <div
          className={`px-4 py-1.5 text-xs font-medium flex items-center justify-between border-b transition-all duration-200 shrink-0 ${
            resolveNotice.type === 'warning'
              ? 'bg-amber-950/80 border-amber-800 text-amber-200'
              : resolveNotice.type === 'error'
              ? 'bg-rose-950/80 border-rose-800 text-rose-200'
              : 'bg-indigo-950/80 border-indigo-800 text-indigo-200'
          }`}
        >
          <div className="flex items-center space-x-2">
            <span>{resolveNotice.type === 'warning' ? '⚠️' : '📍'}</span>
            <span>{resolveNotice.message}</span>
          </div>
          <button
            onClick={() => setResolveNotice(null)}
            className="text-slate-400 hover:text-white text-xs ml-3"
          >
            ✕
          </button>
        </div>
      )}

      {/* Main Workspace (Desktop 3-Pane Layout with Interactive Dividers) */}
      <main ref={mainContainerRef} className="flex-1 flex flex-col overflow-hidden">
        {/* Top Split: Left Pane (PDF Viewer) & Right Pane (Extracted Content) */}
        <div ref={topSplitRef} className="flex-1 flex overflow-hidden">
          {/* Left Pane: Original Document Viewer */}
          <div style={{ width: `${splitRatio}%` }} className="h-full flex flex-col">
            <PDFViewer
              documentId={activeDocId}
              currentPage={currentPage}
              totalPages={metadata?.page_count || extractedContent?.page_count || 1}
              onPageChange={(p) => {
                setCurrentPage(p);
                setActiveHighlight(null);
                setSelectedElementId(null);
                setSelectedElementType(null);
              }}
              activeHighlight={activeHighlight}
              onClearHighlight={() => {
                setActiveHighlight(null);
                setSelectedElementId(null);
                setSelectedElementType(null);
              }}
              onPageClick={handlePageElementClick}
              layoutRegions={activePage?.layout_regions || []}
              rulingLines={activePage?.ruling_lines || []}
            />
          </div>

          {/* Draggable Vertical Splitter */}
          <div
            onMouseDown={startHorizontalDrag}
            className="w-1.5 hover:w-2 bg-slate-800 hover:bg-indigo-500 active:bg-indigo-600 cursor-col-resize select-none shrink-0 transition-all z-10 flex items-center justify-center group"
            title="Drag horizontally to resize Left & Right panes"
          >
            <div className="w-0.5 h-8 bg-slate-600 group-hover:bg-white rounded"></div>
          </div>

          {/* Right Pane: Extracted Structured & Raw Content */}
          <div style={{ width: `${100 - splitRatio}%` }} className="h-full flex flex-col">
            <ExtractedContent
              content={extractedContent}
              loading={isLoading}
              currentPage={currentPage}
              totalPages={metadata?.page_count || extractedContent?.page_count || 1}
              onPageChange={(p) => {
                setCurrentPage(p);
                setActiveHighlight(null);
                setSelectedElementId(null);
                setSelectedElementType(null);
              }}
              onNavigateToCitation={handleNavigateToCitation}
              selectedElementId={selectedElementId}
              selectedElementType={selectedElementType}
            />
          </div>
        </div>

        {/* Draggable Horizontal Splitter */}
        <div
          onMouseDown={startVerticalDrag}
          className="h-1.5 hover:h-2 bg-slate-800 hover:bg-indigo-500 active:bg-indigo-600 cursor-row-resize select-none shrink-0 transition-all z-10 flex items-center justify-center group"
          title="Drag vertically to resize Workspace & Chatbot"
        >
          <div className="h-0.5 w-12 bg-slate-600 group-hover:bg-white rounded"></div>
        </div>

        {/* Bottom Pane: Document-Aware Chatbot */}
        <div style={{ height: `${bottomHeight}px` }} className="shrink-0 overflow-hidden">
          <ChatBot
            documentId={activeDocId}
            onCitationClick={handleNavigateToCitation}
          />
        </div>
      </main>
    </div>
  );
};
export default App;
