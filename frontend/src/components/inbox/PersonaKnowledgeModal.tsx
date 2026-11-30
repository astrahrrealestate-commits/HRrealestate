"use client";

import React, { useState, useEffect } from "react";
import { createPortal } from "react-dom";
import {
  X,
  UserCheck,
  BookOpen,
  FileText,
  Search,
  Check,
  Loader2,
  ExternalLink,
  Save,
  RotateCcw,
} from "lucide-react";
import { cn } from "@/lib/utils";
import {
  getOwnerPersona,
  saveOwnerPersona,
  resetOwnerPersona,
  listDocuments,
  OwnerPersona,
  DocumentLibraryItem,
} from "@/lib/api";

export interface PersonaKnowledgeModalProps {
  isOpen: boolean;
  onClose: () => void;
  draftPersona?: {
    actingAs: string;
    name: string;
    version: number;
  };
  onPersonaUpdated?: (updated: OwnerPersona) => void;
}

export function PersonaKnowledgeModal({
  isOpen,
  onClose,
  draftPersona,
  onPersonaUpdated,
}: PersonaKnowledgeModalProps) {
  const [mounted, setMounted] = useState(false);
  const [activeTab, setActiveTab] = useState<"persona" | "knowledge">("persona");

  // Persona State
  const [persona, setPersona] = useState<OwnerPersona | null>(null);
  const [personaContent, setPersonaContent] = useState("");
  const [isLoadingPersona, setIsLoadingPersona] = useState(false);
  const [isSavingPersona, setIsSavingPersona] = useState(false);
  const [personaSaveMsg, setPersonaSaveMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  // Knowledge Base State
  const [documents, setDocuments] = useState<DocumentLibraryItem[]>([]);
  const [isLoadingDocs, setIsLoadingDocs] = useState(false);
  const [docsSearch, setDocsSearch] = useState("");

  useEffect(() => {
    setMounted(true);
  }, []);

  // Fetch persona & documents when modal opens
  useEffect(() => {
    if (!isOpen) return;

    let cancelled = false;

    setIsLoadingPersona(true);
    setPersonaSaveMsg(null);
    getOwnerPersona()
      .then((p) => {
        if (!cancelled && p) {
          setPersona(p);
          setPersonaContent(p.content || "");
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setIsLoadingPersona(false);
      });

    setIsLoadingDocs(true);
    listDocuments({ limit: 50 })
      .then((res) => {
        if (!cancelled && res.ok && Array.isArray(res.items)) {
          setDocuments(res.items);
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setIsLoadingDocs(false);
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen]);

  // Handle Escape key
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  const handleSavePersona = async () => {
    if (!personaContent.trim()) return;
    setIsSavingPersona(true);
    setPersonaSaveMsg(null);
    try {
      const res = await saveOwnerPersona({
        content: personaContent.trim(),
        name: persona?.name || draftPersona?.name || "persona.md",
      });
      if ("error" in res) {
        setPersonaSaveMsg({ type: "error", text: res.error || "Failed to save persona." });
      } else if (res.persona) {
        setPersona(res.persona);
        setPersonaContent(res.persona.content);
        setPersonaSaveMsg({ type: "success", text: "Persona instructions updated successfully." });
        onPersonaUpdated?.(res.persona);
        setTimeout(() => setPersonaSaveMsg(null), 3500);
      }
    } catch (e: any) {
      setPersonaSaveMsg({ type: "error", text: e?.message || "Error saving persona." });
    } finally {
      setIsSavingPersona(false);
    }
  };

  const handleResetPersona = async () => {
    if (!window.confirm("Reset persona to system default? Any custom voice instructions will be overwritten.")) return;
    setIsSavingPersona(true);
    try {
      const p = await resetOwnerPersona();
      if (p) {
        setPersona(p);
        setPersonaContent(p.content);
        setPersonaSaveMsg({ type: "success", text: "Reset to system default." });
        onPersonaUpdated?.(p);
        setTimeout(() => setPersonaSaveMsg(null), 3000);
      }
    } catch {
      setPersonaSaveMsg({ type: "error", text: "Failed to reset persona." });
    } finally {
      setIsSavingPersona(false);
    }
  };

  if (!isOpen || !mounted) return null;

  const actingAsName = draftPersona?.actingAs || persona?.name?.replace(/\.md$/i, "") || "Harjot";
  const versionNum = persona?.version ?? draftPersona?.version ?? 1;

  const filteredDocs = documents.filter((d) => {
    if (!docsSearch.trim()) return true;
    const q = docsSearch.toLowerCase();
    return (
      (d.title && d.title.toLowerCase().includes(q)) ||
      (d.doc_type && d.doc_type.toLowerCase().includes(q)) ||
      (d.summary && d.summary.toLowerCase().includes(q)) ||
      (d.snippet && d.snippet.toLowerCase().includes(q))
    );
  });

  const modalContent = (
    <div className="fixed inset-0 z-[100] flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in duration-150">
      {/* Click outside backdrop */}
      <div className="absolute inset-0" onClick={onClose} aria-hidden="true" />

      {/* Main dialog container */}
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="persona-modal-title"
        className={cn(
          "relative z-10 w-full sm:max-w-2xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800",
          "rounded-t-2xl sm:rounded-xl shadow-2xl flex flex-col max-h-[90vh] sm:max-h-[82vh] overflow-hidden text-zinc-900 dark:text-zinc-100"
        )}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 sm:px-5 py-3.5 border-b border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-900/70 shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-zinc-100 dark:bg-zinc-800 border border-zinc-200 dark:border-zinc-700/60 flex items-center justify-center shrink-0">
              <UserCheck className="w-4 h-4 text-zinc-700 dark:text-zinc-300" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h3 id="persona-modal-title" className="text-sm font-semibold text-zinc-900 dark:text-zinc-100 truncate">
                  Acting as {actingAsName}
                </h3>
                <span className="text-[10.5px] font-mono px-1.5 py-0.5 rounded bg-zinc-200/70 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300 border border-zinc-300/50 dark:border-zinc-700/50 shrink-0">
                  v{versionNum}
                </span>
              </div>
              <p className="text-[11.5px] text-zinc-500 dark:text-zinc-400 truncate">
                AI writing voice guidelines & grounded knowledge base
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-7 h-7 rounded-md inline-flex items-center justify-center text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors cursor-pointer"
            aria-label="Close dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Navigation Tabs (Strictly monochrome) */}
        <div className="flex items-center gap-1 px-4 sm:px-5 pt-2 border-b border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 shrink-0">
          <button
            type="button"
            onClick={() => setActiveTab("persona")}
            className={cn(
              "flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 transition-colors cursor-pointer",
              activeTab === "persona"
                ? "border-zinc-900 dark:border-zinc-100 text-zinc-900 dark:text-zinc-100 font-semibold"
                : "border-transparent text-zinc-500 dark:text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-300"
            )}
          >
            <UserCheck className="w-3.5 h-3.5" />
            <span>AI Persona & Voice</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("knowledge")}
            className={cn(
              "flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 transition-colors cursor-pointer",
              activeTab === "knowledge"
                ? "border-zinc-900 dark:border-zinc-100 text-zinc-900 dark:text-zinc-100 font-semibold"
                : "border-transparent text-zinc-500 dark:text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-300"
            )}
          >
            <BookOpen className="w-3.5 h-3.5" />
            <span>Knowledge Base ({documents.length})</span>
          </button>
        </div>

        {/* Tab 1: AI Writing Persona */}
        {activeTab === "persona" && (
          <div className="p-4 sm:p-5 flex-1 overflow-y-auto space-y-3.5">
            <div className="flex items-center justify-between text-xs text-zinc-500 dark:text-zinc-400">
              <span>Edit the tone, rules, and phrasing Astra follows when drafting responses:</span>
              {persona?.updated_at && (
                <span className="text-[11px] font-mono text-zinc-400">
                  Last updated: {new Date(persona.updated_at).toLocaleDateString()}
                </span>
              )}
            </div>

            {isLoadingPersona ? (
              <div className="flex flex-col items-center justify-center py-12 text-zinc-400 space-y-2">
                <Loader2 className="w-5 h-5 animate-spin" />
                <span className="text-xs">Loading persona guidelines...</span>
              </div>
            ) : (
              <div className="space-y-2">
                <textarea
                  value={personaContent}
                  onChange={(e) => setPersonaContent(e.target.value)}
                  placeholder="Enter persona guidelines, signature rules, and tone instructions..."
                  rows={11}
                  className={cn(
                    "w-full text-xs font-mono leading-relaxed p-3 rounded-lg resize-y",
                    "bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800",
                    "text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400",
                    "focus:outline-none focus:ring-1 focus:ring-zinc-400 dark:focus:ring-zinc-600"
                  )}
                />
                <div className="flex items-center justify-between text-[11px] text-zinc-400">
                  <span>{personaContent.length} characters</span>
                  <span>Markdown formatting supported</span>
                </div>
              </div>
            )}

            {personaSaveMsg && (
              <div
                className={cn(
                  "p-2.5 rounded-lg text-xs flex items-center gap-2 border",
                  personaSaveMsg.type === "success"
                    ? "bg-zinc-100 dark:bg-zinc-800 border-zinc-300 dark:border-zinc-700 text-zinc-900 dark:text-zinc-100"
                    : "bg-zinc-100 dark:bg-zinc-800 border-zinc-400 dark:border-zinc-600 text-zinc-900 dark:text-zinc-100"
                )}
              >
                {personaSaveMsg.type === "success" ? (
                  <Check className="w-3.5 h-3.5 text-zinc-700 dark:text-zinc-300 shrink-0" />
                ) : (
                  <X className="w-3.5 h-3.5 text-zinc-700 dark:text-zinc-300 shrink-0" />
                )}
                <span>{personaSaveMsg.text}</span>
              </div>
            )}
          </div>
        )}

        {/* Tab 2: Knowledge Base Documents */}
        {activeTab === "knowledge" && (
          <div className="p-4 sm:p-5 flex-1 overflow-y-auto space-y-3">
            {/* Search filter */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
              <input
                type="text"
                value={docsSearch}
                onChange={(e) => setDocsSearch(e.target.value)}
                placeholder="Filter contracts, house rules, and reference files..."
                className={cn(
                  "w-full h-8 pl-8 pr-3 text-xs rounded-lg",
                  "bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800",
                  "text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400",
                  "focus:outline-none focus:ring-1 focus:ring-zinc-400 dark:focus:ring-zinc-600"
                )}
              />
            </div>

            {/* List */}
            {isLoadingDocs ? (
              <div className="flex flex-col items-center justify-center py-12 text-zinc-400 space-y-2">
                <Loader2 className="w-5 h-5 animate-spin" />
                <span className="text-xs">Loading knowledge documents...</span>
              </div>
            ) : filteredDocs.length === 0 ? (
              <div className="text-center py-10 text-xs text-zinc-400 space-y-1">
                <p>No documents found matching your filter.</p>
                <p className="text-[11px] text-zinc-500">
                  Documents added to your knowledge base are automatically indexed for draft generation.
                </p>
              </div>
            ) : (
              <div className="space-y-2 max-h-[46vh] overflow-y-auto pr-1">
                {filteredDocs.map((doc) => (
                  <div
                    key={doc.id}
                    className="p-2.5 rounded-lg border border-zinc-200/80 dark:border-zinc-800 bg-zinc-50/50 dark:bg-zinc-900/50 hover:bg-zinc-50 dark:hover:bg-zinc-800/40 transition-colors"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-start gap-2 min-w-0">
                        <FileText className="w-3.5 h-3.5 text-zinc-500 dark:text-zinc-400 shrink-0 mt-0.5" />
                        <div className="min-w-0">
                          <h4 className="text-xs font-semibold text-zinc-900 dark:text-zinc-100 truncate">
                            {doc.title || "Untitled Document"}
                          </h4>
                          {doc.summary && (
                            <p className="text-[11px] text-zinc-500 dark:text-zinc-400 line-clamp-2 mt-0.5">
                              {doc.summary}
                            </p>
                          )}
                        </div>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        {doc.doc_type && (
                          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-zinc-200/70 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300 border border-zinc-300/50 dark:border-zinc-700/50">
                            {doc.doc_type.replace(/_/g, " ")}
                          </span>
                        )}
                        {doc.drive_url && (
                          <a
                            href={doc.drive_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-200 p-0.5"
                            title="Open document"
                          >
                            <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Footer Actions */}
        <div className="flex items-center justify-between px-4 sm:px-5 py-3 border-t border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-900/70 shrink-0">
          <div className="flex items-center gap-2">
            {activeTab === "persona" ? (
              <button
                type="button"
                onClick={handleResetPersona}
                disabled={isSavingPersona || isLoadingPersona}
                className="inline-flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200 transition-colors disabled:opacity-50 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Reset default</span>
              </button>
            ) : (
              <a
                href="/knowledge"
                className="inline-flex items-center gap-1 text-[11px] text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200 transition-colors"
              >
                <span>Full knowledge library</span>
                <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded-lg text-xs font-medium text-zinc-600 dark:text-zinc-300 hover:bg-zinc-200/60 dark:hover:bg-zinc-800 transition-colors cursor-pointer"
            >
              Close
            </button>
            {activeTab === "persona" && (
              <button
                type="button"
                onClick={handleSavePersona}
                disabled={isSavingPersona || isLoadingPersona}
                className={cn(
                  "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer",
                  "bg-zinc-900 dark:bg-zinc-100 text-white dark:text-zinc-900 hover:bg-zinc-800 dark:hover:bg-zinc-200",
                  "disabled:opacity-50"
                )}
              >
                {isSavingPersona ? (
                  <Loader2 className="w-3 h-3 animate-spin" />
                ) : (
                  <Save className="w-3 h-3" />
                )}
                <span>Save Persona</span>
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );

  return createPortal(modalContent, document.body);
}
