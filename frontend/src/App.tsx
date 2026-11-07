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
  DocumentListResponse,
} from './types/api';

type SidebarTab = 'library' | 'recent' | 'settings';

export const App: React.FC = () => {
  const [activeDocId, setActiveDocId] = useState<string>('');
  const [metadata, setMetadata] = useState<DocumentMetadataResponse | null>(null);
  const [extractedContent, setExtractedContent] = useState<ExtractedContentResponse | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);
  const [activeHighlight, setActiveHighlight] = useState<BoundingBox | null>(null);
  const [selectedElementId, setSelectedElementId] = useState<string | null>(null);
  const [selectedElementType, setSelectedElementType] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [uploadStatusText, setUploadStatusText] = useState<string>('Processing...');
  const [documentList, setDocumentList] = useState<DocumentMetadataResponse[]>([]);
  const [recentDocs, setRecentDocs] = useState<string[]>([]);

  // Navigation & Layout State
  const [sidebarOpen, setSidebarOpen] = useState<boolean>(true);
  const [activeSidebarTab, setActiveSidebarTab] = useState<SidebarTab>('library');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [isDraggingOver, setIsDraggingOver] = useState<boolean>(false);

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
    const timer = setTimeout(() => setResolveNotice(null), 4000);
    return () => clearTimeout(timer);
  }, [resolveNotice]);

  // Load document library from backend on startup
  const fetchDocumentLibrary = async () => {
    try {
      const res = await fetch('/api/v1/documents');
      if (res.ok) {
        const data: DocumentListResponse = await res.json();
        if (data.documents && data.documents.length > 0) {
          setDocumentList(data.documents);
          if (!activeDocId) {
            setActiveDocId(data.documents[0].document_id);
          }
        }
      }
    } catch (err) {
      console.error('Failed to load document library:', err);
    }
  };

  useEffect(() => {
    fetchDocumentLibrary();
  }, []);

  // Fetch model inventory & active profile
  useEffect(() => {
    fetch('/api/v1/models')
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data) setModelInfo(data);
      })
      .catch((err) => console.debug('Failed to fetch models:', err));
  }, []);

  // Track recent documents
  useEffect(() => {
    if (activeDocId) {
      setRecentDocs((prev) => [activeDocId, ...prev.filter((id) => id !== activeDocId)].slice(0, 8));
    }
  }, [activeDocId]);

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
    if (!activeDocId) {
      setMetadata(null);
      setExtractedContent(null);
      return;
    }

    let isMounted = true;
    setIsLoading(true);
    setMetadata(null);
    setExtractedContent(null);
    setCurrentPage(1);
    setActiveHighlight(null);
    setSelectedElementId(null);
    setSelectedElementType(null);

    Promise.all([
      fetch(`/api/v1/documents/${activeDocId}/metadata`).then((r) => (r.ok ? r.json() : null)),
      fetch(`/api/v1/documents/${activeDocId}/extracted`).then((r) => (r.ok ? r.json() : null)),
    ])
      .then(([metaData, extData]: [DocumentMetadataResponse | null, ExtractedContentResponse | null]) => {
        if (!isMounted) return;
        if (metaData) setMetadata(metaData);
        if (extData) setExtractedContent(extData);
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

  // Bidirectional navigation from ChatBot or ExtractedContent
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

  // PDF Page Click -> Extracted Content resolution (Direction B)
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

  // Upload PDF Handler (File picker or Drag & Drop)
  const processUploadedFile = async (file: File) => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      setResolveNotice({
        type: 'error',
        message: 'Invalid file type: Please upload a valid PDF document.',
      });
      return;
    }

    setIsUploading(true);
    setUploadStatusText('Inspecting & Classifying...');
    try {
      const arrayBuffer = await file.arrayBuffer();
      setUploadStatusText('Extracting Content & Building CDO...');
      const res = await fetch(`/api/v1/documents/upload?filename=${encodeURIComponent(file.name)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/pdf' },
        body: arrayBuffer,
      });

      if (!res.ok) {
        const errorData = await res.json().catch(() => ({}));
        throw new Error(errorData.detail || `Upload failed with status ${res.status}`);
      }

      const data: DocumentUploadResponse = await res.json();
      setUploadStatusText('Registering in Library...');

      await fetchDocumentLibrary();
      setActiveDocId(data.document_id);

      setResolveNotice({
        type: 'info',
        message: `Successfully processed "${data.filename}" (${data.page_count} pages, ${data.modality}). CDO validated!`,
      });
    } catch (err: any) {
      setResolveNotice({
        type: 'error',
        message: `Upload error: ${err.message || 'Failed to process document'}`,
      });
    } finally {
      setIsUploading(false);
      setUploadStatusText('Processing...');
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const handleFileInputChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) processUploadedFile(file);
  };

  // Drag and Drop listeners
  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDraggingOver(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDraggingOver(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDraggingOver(false);
    const files = e.dataTransfer.files;
    if (files && files.length > 0) {
      processUploadedFile(files[0]);
    }
  };

  // Export handlers
  const handleExport = (format: 'xlsx' | 'json') => {
    if (!activeDocId) return;
    const url = `/api/v1/documents/${activeDocId}/export?format=${format}`;
    const a = document.createElement('a');
    a.href = url;
    a.download = '';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setResolveNotice({
      type: 'info',
      message: `Exporting document in ${format.toUpperCase()} format...`,
    });
  };

  // Filtered documents
  const filteredDocuments = documentList.filter((doc) => {
    const q = searchQuery.toLowerCase().trim();
    if (!q) return true;
    return (
      doc.filename.toLowerCase().includes(q) ||
      doc.document_id.toLowerCase().includes(q) ||
      (doc.domain && doc.domain.toLowerCase().includes(q))
    );
  });

  return (
    <div
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className="flex h-screen w-screen bg-slate-950 font-sans text-slate-100 overflow-hidden relative"
    >
      {/* Global Drag-and-Drop Active Overlay */}
      {isDraggingOver && (
        <div className="absolute inset-0 z-50 bg-indigo-950/80 backdrop-blur-sm border-4 border-dashed border-indigo-400 flex flex-col items-center justify-center pointer-events-none animate-pulse">
          <div className="h-16 w-16 rounded-full bg-indigo-600/50 flex items-center justify-center text-3xl mb-4 text-white">
            📄
          </div>
          <p className="text-xl font-bold text-white tracking-wide">Drop PDF here to process</p>
          <p className="text-sm text-indigo-300 mt-1">Autonomous inspection, classification, table extraction, and CDO validation</p>
        </div>
      )}

      {/* =========================================================================
          LEFT NAVIGATION SIDEBAR (Collapsible, Enterprise Document Workspace)
         ========================================================================= */}
      <aside
        className={`${
          sidebarOpen ? 'w-80' : 'w-14'
        } bg-slate-900 border-r border-slate-800 flex flex-col shrink-0 transition-all duration-200 z-20 overflow-hidden select-none`}
      >
        {/* Sidebar Header & Brand */}
        <div className="h-14 px-3 border-b border-slate-800 flex items-center justify-between shrink-0 bg-slate-925">
          <div className="flex items-center space-x-2.5 overflow-hidden">
            <div className="h-8 w-8 rounded-lg bg-gradient-to-br from-indigo-500 to-indigo-700 flex items-center justify-center font-bold text-white shadow-md shrink-0">
              DA
            </div>
            {sidebarOpen && (
              <div className="truncate">
                <h1 className="text-sm font-bold text-white tracking-wide truncate">DocAgent</h1>
                <p className="text-[10px] text-slate-400 truncate">Document Intelligence</p>
              </div>
            )}
          </div>
          <button
            onClick={() => setSidebarOpen(!sidebarOpen)}
            className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-white text-xs transition-colors"
            title={sidebarOpen ? 'Collapse sidebar' : 'Expand sidebar'}
          >
            {sidebarOpen ? '◀' : '▶'}
          </button>
        </div>

        {/* Navigation Rail Tabs */}
        <div className="flex border-b border-slate-800 bg-slate-900/60 p-1 space-x-1 shrink-0">
          <button
            onClick={() => {
              setActiveSidebarTab('library');
              if (!sidebarOpen) setSidebarOpen(true);
            }}
            className={`flex-1 py-1.5 px-2 rounded text-xs font-medium flex items-center justify-center space-x-1.5 transition-colors ${
              activeSidebarTab === 'library'
                ? 'bg-indigo-600/30 text-indigo-300 border border-indigo-500/40 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'
            }`}
            title="Document Library"
          >
            <span>📁</span>
            {sidebarOpen && <span>Library</span>}
          </button>
          <button
            onClick={() => {
              setActiveSidebarTab('recent');
              if (!sidebarOpen) setSidebarOpen(true);
            }}
            className={`flex-1 py-1.5 px-2 rounded text-xs font-medium flex items-center justify-center space-x-1.5 transition-colors ${
              activeSidebarTab === 'recent'
                ? 'bg-indigo-600/30 text-indigo-300 border border-indigo-500/40 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'
            }`}
            title="Recent Documents"
          >
            <span>🕒</span>
            {sidebarOpen && <span>Recent</span>}
          </button>
          <button
            onClick={() => {
              setActiveSidebarTab('settings');
              if (!sidebarOpen) setSidebarOpen(true);
            }}
            className={`flex-1 py-1.5 px-2 rounded text-xs font-medium flex items-center justify-center space-x-1.5 transition-colors ${
              activeSidebarTab === 'settings'
                ? 'bg-indigo-600/30 text-indigo-300 border border-indigo-500/40 shadow-sm'
                : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800'
            }`}
            title="Model Settings"
          >
            <span>⚙️</span>
            {sidebarOpen && <span>Settings</span>}
          </button>
        </div>

        {/* Sidebar Content Body */}
        {sidebarOpen ? (
          <div className="flex-1 flex flex-col overflow-hidden">
            {activeSidebarTab === 'library' && (
              <>
                {/* Search & Upload Action */}
                <div className="p-3 border-b border-slate-800/80 space-y-2 shrink-0">
                  <div className="relative">
                    <input
                      type="text"
                      placeholder="Search documents..."
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500"
                    />
                    {searchQuery && (
                      <button
                        onClick={() => setSearchQuery('')}
                        className="absolute right-2 top-1.5 text-xs text-slate-500 hover:text-white"
                      >
                        ✕
                      </button>
                    )}
                  </div>

                  <button
                    onClick={() => fileInputRef.current?.click()}
                    disabled={isUploading}
                    className="w-full flex items-center justify-center space-x-2 py-2 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white transition-all shadow-sm"
                  >
                    {isUploading ? (
                      <>
                        <div className="animate-spin rounded-full h-3.5 w-3.5 border-b-2 border-white"></div>
                        <span>{uploadStatusText}</span>
                      </>
                    ) : (
                      <>
                        <span>Upload PDF</span>
                        <span className="text-[14px]">↑</span>
                      </>
                    )}
                  </button>
                </div>

                {/* Document List */}
                <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
                  <div className="text-[11px] font-semibold text-slate-400 px-2 py-1 flex items-center justify-between">
                    <span>DOCUMENTS ({filteredDocuments.length})</span>
                    <button
                      onClick={fetchDocumentLibrary}
                      className="text-slate-500 hover:text-indigo-400 text-[10px]"
                      title="Refresh library"
                    >
                      ↻ Refresh
                    </button>
                  </div>

                  {filteredDocuments.length === 0 ? (
                    <div className="p-4 text-center text-slate-500 text-xs">
                      No documents matching query
                    </div>
                  ) : (
                    filteredDocuments.map((doc) => {
                      const isActive = doc.document_id === activeDocId;
                      const cleanName = doc.filename.replace(/^doc_[a-f0-9]{16}_/, '').replace(/^[a-f0-9]{16}_/, '');
                      return (
                        <div
                          key={doc.document_id}
                          onClick={() => setActiveDocId(doc.document_id)}
                          className={`p-2.5 rounded-lg cursor-pointer border transition-all text-xs flex flex-col space-y-1 ${
                            isActive
                              ? 'bg-indigo-950/60 border-indigo-500/80 shadow-md ring-1 ring-indigo-500/30'
                              : 'bg-slate-850/60 border-slate-800 hover:bg-slate-800/80 hover:border-slate-700'
                          }`}
                        >
                          <div className="flex items-start justify-between space-x-1">
                            <span className="font-medium text-slate-200 line-clamp-2 leading-snug">
                              {cleanName}
                            </span>
                            {doc.has_cdo && (
                              <span
                                className="px-1.5 py-0.5 rounded text-[9px] font-semibold bg-emerald-950/80 border border-emerald-800 text-emerald-300 shrink-0"
                                title="Validated Canonical Document Object"
                              >
                                CDO
                              </span>
                            )}
                          </div>

                          <div className="flex items-center space-x-2 text-[10px] text-slate-400 pt-0.5">
                            <span className="font-mono">{doc.page_count} pgs</span>
                            <span>•</span>
                            <span className="capitalize">{doc.modality || 'Digital'}</span>
                            {doc.domain && (
                              <>
                                <span>•</span>
                                <span className="capitalize text-indigo-300">{doc.domain}</span>
                              </>
                            )}
                          </div>
                        </div>
                      );
                    })
                  )}
                </div>
              </>
            )}

            {activeSidebarTab === 'recent' && (
              <div className="flex-1 overflow-y-auto p-2 space-y-1.5">
                <div className="text-[11px] font-semibold text-slate-400 px-2 py-1">
                  RECENTLY VIEWED ({recentDocs.length})
                </div>
                {recentDocs.map((docId) => {
                  const doc = documentList.find((d) => d.document_id === docId);
                  if (!doc) return null;
                  const isActive = doc.document_id === activeDocId;
                  const cleanName = doc.filename.replace(/^doc_[a-f0-9]{16}_/, '').replace(/^[a-f0-9]{16}_/, '');
                  return (
                    <div
                      key={doc.document_id}
                      onClick={() => setActiveDocId(doc.document_id)}
                      className={`p-2.5 rounded-lg cursor-pointer border transition-all text-xs flex flex-col space-y-1 ${
                        isActive
                          ? 'bg-indigo-950/60 border-indigo-500/80 shadow-md ring-1 ring-indigo-500/30'
                          : 'bg-slate-850/60 border-slate-800 hover:bg-slate-800'
                      }`}
                    >
                      <span className="font-medium text-slate-200 truncate">{cleanName}</span>
                      <div className="flex items-center space-x-2 text-[10px] text-slate-400">
                        <span>{doc.page_count} pages</span>
                        <span>•</span>
                        <span className="text-indigo-300">{doc.domain || 'general'}</span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}

            {activeSidebarTab === 'settings' && (
              <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
                <div>
                  <h3 className="font-semibold text-slate-200 text-xs mb-1">Local Model Configuration</h3>
                  <p className="text-slate-400 text-[11px] leading-relaxed">
                    DocAgent operates completely local-first via Ollama inference server.
                  </p>
                </div>

                <div className="space-y-2 bg-slate-950 p-3 rounded-lg border border-slate-800">
                  <label className="text-slate-300 font-medium block">Active Profile</label>
                  <select
                    value={modelInfo?.active_profile || 'local_balanced'}
                    onChange={(e) => handleProfileSwitch(e.target.value)}
                    disabled={isSwitchingProfile}
                    className="w-full bg-slate-900 border border-slate-700 rounded px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none"
                  >
                    <option value="local_balanced">Balanced (Qwen 2.5 7B)</option>
                    <option value="local_lightweight">Lightweight (Qwen 2.5 3B)</option>
                    <option value="local_multimodal">Multimodal (Gemma 3 4B)</option>
                  </select>

                  <div className="pt-2 text-[11px] text-slate-400 space-y-1">
                    <div>
                      Primary LLM:{' '}
                      <span className="text-indigo-300 font-mono">
                        {modelInfo?.primary_llm || 'qwen2.5:7b-instruct'}
                      </span>
                    </div>
                    <div>
                      Ollama Endpoint:{' '}
                      <span className="text-slate-300 font-mono">http://127.0.0.1:11434</span>
                    </div>
                    <div>
                      Status: <span className="text-emerald-400 font-medium">✓ Connected (Local)</span>
                    </div>
                  </div>
                </div>

                <div className="space-y-1.5 bg-slate-950 p-3 rounded-lg border border-slate-800 text-[11px] text-slate-400">
                  <h4 className="font-semibold text-slate-200 text-xs mb-1">Extraction Capabilities</h4>
                  <div className="flex justify-between">
                    <span>PDFium Parser:</span> <span className="text-emerald-400">Available</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Surya OCR:</span> <span className="text-emerald-400">Available</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Table Reconstructor:</span> <span className="text-emerald-400">Available</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Excel Exporter:</span> <span className="text-emerald-400">Available</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        ) : (
          /* Collapsed Sidebar Rail Icons */
          <div className="flex-1 flex flex-col items-center py-3 space-y-3">
            <button
              onClick={() => {
                setActiveSidebarTab('library');
                setSidebarOpen(true);
              }}
              className="p-2 rounded hover:bg-slate-800 text-slate-300 hover:text-white text-base"
              title="Open Document Library"
            >
              📁
            </button>
            <button
              onClick={() => {
                setActiveSidebarTab('recent');
                setSidebarOpen(true);
              }}
              className="p-2 rounded hover:bg-slate-800 text-slate-300 hover:text-white text-base"
              title="Recent Documents"
            >
              🕒
            </button>
            <button
              onClick={() => {
                setActiveSidebarTab('settings');
                setSidebarOpen(true);
              }}
              className="p-2 rounded hover:bg-slate-800 text-slate-300 hover:text-white text-base"
              title="Settings"
            >
              ⚙️
            </button>
          </div>
        )}
      </aside>

      {/* Hidden File Input for Upload */}
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,application/pdf"
        onChange={handleFileInputChange}
        className="hidden"
      />

      {/* =========================================================================
          MAIN APPLICATION WORKSPACE (Top Header + 2-Pane Split + Bottom Chatbot)
         ========================================================================= */}
      <div className="flex-1 flex flex-col h-screen overflow-hidden">
        {/* Top Header Bar */}
        <header className="h-14 bg-slate-900 border-b border-slate-800 px-4 flex items-center justify-between shrink-0">
          <div className="flex items-center space-x-3 overflow-hidden">
            {!sidebarOpen && (
              <button
                onClick={() => setSidebarOpen(true)}
                className="p-1.5 rounded hover:bg-slate-800 text-slate-400 hover:text-white text-xs mr-1"
                title="Open Sidebar"
              >
                ☰
              </button>
            )}

            <div className="truncate">
              <div className="flex items-center space-x-2">
                <h2 className="text-sm font-bold text-white truncate max-w-md">
                  {metadata?.filename || 'No document selected'}
                </h2>
                {metadata?.domain && (
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-indigo-950 text-indigo-300 border border-indigo-800 capitalize">
                    {metadata.domain}
                  </span>
                )}
              </div>
              <p className="text-[10px] text-slate-400 font-mono truncate">
                {activeDocId || 'Select or upload a PDF document'}
              </p>
            </div>
          </div>

          {/* Quick Actions & Export Buttons */}
          <div className="flex items-center space-x-2.5">
            {metadata && (
              <>
                <button
                  onClick={() => handleExport('xlsx')}
                  className="flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg bg-emerald-950/80 hover:bg-emerald-900 border border-emerald-700/80 text-xs font-medium text-emerald-200 transition-colors shadow-sm"
                  title="Export all extracted tables to Microsoft Excel (.xlsx)"
                >
                  <span>📊</span>
                  <span>Export Excel</span>
                </button>

                <button
                  onClick={() => handleExport('json')}
                  className="flex items-center space-x-1.5 px-2.5 py-1.5 rounded-lg bg-slate-850 hover:bg-slate-800 border border-slate-700 text-xs font-medium text-slate-200 transition-colors shadow-sm"
                  title="Export complete Canonical Document Object as JSON (.json)"
                >
                  <span>💾</span>
                  <span>Export JSON</span>
                </button>
              </>
            )}

            <button
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploading}
              className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white transition-colors shadow-sm"
            >
              {isUploading ? (
                <>
                  <div className="animate-spin rounded-full h-3 w-3 border-b-2 border-white"></div>
                  <span>{uploadStatusText}</span>
                </>
              ) : (
                <>
                  <span>Upload PDF</span>
                  <span>↑</span>
                </>
              )}
            </button>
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
              <span>{resolveNotice.type === 'warning' ? '⚠️' : resolveNotice.type === 'error' ? '❌' : '📍'}</span>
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

        {/* Main 2-Pane Synchronized Workspace */}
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
                onSelectRegion={(reg) => {
                  setActiveHighlight({
                    ...reg.bbox,
                    label: `${reg.region_type.toUpperCase()} #${reg.reading_order}`,
                  });
                }}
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

          {/* Bottom Pane: Document-Aware Natural Language Chatbot */}
          <div style={{ height: `${bottomHeight}px` }} className="shrink-0 overflow-hidden">
            <ChatBot
              documentId={activeDocId}
              onCitationClick={handleNavigateToCitation}
            />
          </div>
        </main>
      </div>
    </div>
  );
};

export default App;
