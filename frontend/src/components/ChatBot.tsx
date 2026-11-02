import React, { useState } from 'react';
import { DocumentChatResponse, DocumentChatCitation, BoundingBox } from '../types/api';

interface ChatMessage {
  id: string;
  sender: 'user' | 'agent';
  text: string;
  citations?: DocumentChatCitation[];
  confidence?: number;
  timestamp: string;
}

interface ChatBotProps {
  documentId: string;
  onCitationClick: (page: number, bbox?: BoundingBox | null) => void;
}

export const ChatBot: React.FC<ChatBotProps> = ({ documentId, onCitationClick }) => {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 'welcome',
      sender: 'agent',
      text: 'I am your autonomous document intelligence assistant. Ask me questions about this document to inspect grounded answers with verifiable citations.',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    },
  ]);
  const [inputQuery, setInputQuery] = useState<string>('');
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  const sampleQuestions = [
    'What is the revenue from operations or total income?',
    'What is the share capital or shareholding structure?',
    'What are the key terms or definitions?',
  ];

  const handleSend = async (queryToSend?: string) => {
    const q = (queryToSend || inputQuery).trim();
    if (!q || !documentId || isSubmitting) return;

    const userMsg: ChatMessage = {
      id: `user_${Date.now()}`,
      sender: 'user',
      text: q,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInputQuery('');
    setIsSubmitting(true);

    try {
      const res = await fetch('/api/v1/agent/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          document_id: documentId,
          question: q,
        }),
      });

      if (!res.ok) {
        throw new Error(`Chat query failed with HTTP ${res.status}`);
      }

      const data: DocumentChatResponse = await res.json();

      const agentMsg: ChatMessage = {
        id: `agent_${Date.now()}`,
        sender: 'agent',
        text: data.answer,
        citations: data.citations,
        confidence: data.confidence,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      };

      setMessages((prev) => [...prev, agentMsg]);

      // Automatically focus first citation if available
      if (data.citations && data.citations.length > 0) {
        onCitationClick(data.citations[0].page_number, data.citations[0].bounding_box);
      }
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err_${Date.now()}`,
          sender: 'agent',
          text: `Error querying document: ${err.message || 'Unknown error'}`,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="flex flex-col h-full bg-slate-900 border-t border-slate-700 text-slate-200">
      {/* Header Bar */}
      <div className="flex items-center justify-between px-4 py-2 bg-slate-800 border-b border-slate-700 text-xs">
        <div className="flex items-center space-x-2">
          <span className="flex h-2 w-2 rounded-full bg-emerald-400"></span>
          <span className="font-semibold text-slate-200">Document Intelligence Chat</span>
          <span className="text-[10px] bg-slate-700 text-slate-400 px-1.5 py-0.5 rounded">
            Deterministic Grounded
          </span>
        </div>

        {/* Quick Suggestion Chips */}
        <div className="hidden lg:flex items-center space-x-1.5">
          <span className="text-[11px] text-slate-400">Suggested:</span>
          {sampleQuestions.map((sq, i) => (
            <button
              key={i}
              onClick={() => handleSend(sq)}
              disabled={isSubmitting}
              className="text-[11px] px-2 py-0.5 rounded bg-slate-700/70 hover:bg-indigo-600/60 hover:text-white transition-colors truncate max-w-xs"
            >
              {sq}
            </button>
          ))}
        </div>
      </div>

      {/* Message History Thread */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex flex-col ${msg.sender === 'user' ? 'items-end' : 'items-start'}`}
          >
            <div
              className={`max-w-2xl px-4 py-2.5 rounded-xl text-xs leading-relaxed shadow-sm ${
                msg.sender === 'user'
                  ? 'bg-indigo-600 text-white rounded-br-none'
                  : 'bg-slate-800 text-slate-200 border border-slate-700 rounded-bl-none'
              }`}
            >
              <div className="whitespace-pre-wrap">{msg.text}</div>

              {/* Verifiable Citation Chips */}
              {msg.citations && msg.citations.length > 0 && (
                <div className="mt-2.5 pt-2 border-t border-slate-700/80 flex flex-wrap gap-1.5 items-center">
                  <span className="text-[10px] uppercase font-bold text-slate-400 tracking-wider">
                    Citations:
                  </span>
                  {msg.citations.map((c, i) => (
                    <button
                      key={c.citation_id || i}
                      onClick={() => onCitationClick(c.page_number, c.bounding_box)}
                      className="inline-flex items-center space-x-1 px-2 py-0.5 rounded text-[11px] font-medium bg-amber-500/15 border border-amber-500/40 text-amber-300 hover:bg-amber-500/30 hover:border-amber-400 transition-all cursor-pointer shadow-sm"
                      title={`Inspect Page ${c.page_number} (${c.element_type}): ${c.source_text.slice(0, 100)}...`}
                    >
                      <span>📍 Page {c.page_number}</span>
                      <span className="text-[9px] opacity-75">
                        ({c.element_type.replace('_', ' ')})
                      </span>
                    </button>
                  ))}
                </div>
              )}

              <div className="mt-1 text-[10px] text-right text-slate-400 opacity-70">
                {msg.timestamp}
              </div>
            </div>
          </div>
        ))}

        {isSubmitting && (
          <div className="flex items-center space-x-2 text-xs text-slate-400 italic py-2">
            <div className="animate-spin rounded-full h-3.5 w-3.5 border-b-2 border-indigo-400"></div>
            <span>Grounding answer against document CDO...</span>
          </div>
        )}
      </div>

      {/* Input Form Bar */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleSend();
        }}
        className="p-3 bg-slate-800 border-t border-slate-700 flex items-center space-x-2"
      >
        <input
          type="text"
          value={inputQuery}
          onChange={(e) => setInputQuery(e.target.value)}
          placeholder="Ask a question about this document (e.g. 'What is the total revenue?')..."
          disabled={isSubmitting}
          className="flex-1 bg-slate-900 border border-slate-600 rounded-lg px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-indigo-500"
        />
        <button
          type="submit"
          disabled={isSubmitting || !inputQuery.trim()}
          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-semibold text-white transition-colors"
        >
          Ask Agent
        </button>
      </form>
    </div>
  );
};
