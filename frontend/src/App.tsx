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

  const fileInputRef = useRef<HTMLInputElement>(null);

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

  // Direction B: Original PDF -> Extracted Content resolution
  const handlePageElementClick = async (page: number, xPct: number, yPct: number) => {
    try {
      const res = await fetch(
        `/api/v1/documents/${activeDocId}/resolve?page=${page}&x_pct=${xPct}&y_pct=${yPct}`
      );
      if (!res.ok) return;
      const data: DocumentResolveElementResponse = await res.json();
      if (data.resolved) {
        if (data.bounding_box) {
          setActiveHighlight(data.bounding_box);
        }
        setSelectedElementId(data.element_id || null);
        setSelectedElementType(data.element_type || null);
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

      {/* Main Workspace (Desktop 3-Pane Layout) */}
      <main className="flex-1 flex flex-col overflow-hidden">
        {/* Top Split: Left Pane (PDF Viewer) & Right Pane (Extracted Content) */}
        <div className="flex-1 flex overflow-hidden">
          {/* Left Pane (50%): Original Document Viewer */}
          <div className="w-1/2 h-full flex flex-col">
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
            />
          </div>

          {/* Right Pane (50%): Extracted Structured & Raw Content */}
          <div className="w-1/2 h-full flex flex-col">
            <ExtractedContent
              content={extractedContent}
              loading={isLoading}
              onNavigateToCitation={handleNavigateToCitation}
              selectedElementId={selectedElementId}
              selectedElementType={selectedElementType}
            />
          </div>
        </div>

        {/* Bottom Pane (Fixed Height 260px): Document-Aware Chatbot */}
        <div className="h-64 shrink-0">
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
