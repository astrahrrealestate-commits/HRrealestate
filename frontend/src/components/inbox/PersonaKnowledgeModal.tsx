"use client";

import React, { useState, useEffect, useRef } from "react";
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
  Upload,
  Eye,
  PenLine,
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

/** Render inline **bold** and `code` spans safely as React nodes. */
function renderInlineMarkdown(text: string): React.ReactNode[] {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return tokens.map((tok, i) => {
    if (tok.startsWith("**") && tok.endsWith("**") && tok.length > 4) {
      return (
        <strong key={i} className="font-semibold text-[var(--ink)]">
          {tok.slice(2, -2)}
        </strong>
      );
    }
    if (tok.startsWith("`") && tok.endsWith("`") && tok.length > 2) {
      return (
        <code
          key={i}
          className="px-1 py-0.5 rounded bg-[var(--selected)] font-mono text-[11px] text-[var(--ink)]"
        >
          {tok.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{tok}</React.Fragment>;
  });
}

/** Lightweight, XSS-safe Markdown preview for persona .md files. */
function MarkdownPreview({ content }: { content: string }) {
  if (!content.trim()) {
    return (
      <p className="text-xs text-[var(--ink-3)] italic py-6 text-center">
        Nothing to preview yet. Switch to Edit or upload a .md file.
      </p>
    );
  }

  const lines = content.split(/\r?\n/);
  const elements: React.ReactNode[] = [];
  let listItems: { ordered: boolean; text: string }[] = [];
  let listKey = 0;

  const flushList = () => {
    if (listItems.length === 0) return;
    const isOrdered = listItems[0].ordered;
    const Tag = isOrdered ? "ol" : "ul";
    elements.push(
      <Tag
        key={`list-${listKey++}`}
        className={cn(
          "pl-5 space-y-1 text-xs leading-relaxed text-[var(--ink-2)]",
          isOrdered ? "list-decimal" : "list-disc"
        )}
      >
        {listItems.map((item, idx) => (
          <li key={idx}>{renderInlineMarkdown(item.text)}</li>
        ))}
      </Tag>
    );
    listItems = [];
  };

  lines.forEach((line, idx) => {
    const trimmed = line.trim();

    if (!trimmed) {
      flushList();
      return;
    }

    if (/^[-*_]{3,}$/.test(trimmed)) {
      flushList();
      elements.push(<hr key={`hr-${idx}`} className="border-[var(--line)] my-2" />);
      return;
    }

    const h1 = trimmed.match(/^#\s+(.+)$/);
    if (h1) {
      flushList();
      elements.push(
        <h1 key={`h1-${idx}`} className="text-sm font-bold text-[var(--ink)] pt-1">
          {renderInlineMarkdown(h1[1])}
        </h1>
      );
      return;
    }

    const h2 = trimmed.match(/^##\s+(.+)$/);
    if (h2) {
      flushList();
      elements.push(
        <h2
          key={`h2-${idx}`}
          className="text-[12.5px] font-semibold text-[var(--ink)] pt-2 border-b border-[var(--line)] pb-1"
        >
          {renderInlineMarkdown(h2[1])}
        </h2>
      );
      return;
    }

    const h3 = trimmed.match(/^###\s+(.+)$/);
    if (h3) {
      flushList();
      elements.push(
        <h3 key={`h3-${idx}`} className="text-xs font-semibold text-[var(--ink)] pt-1.5">
          {renderInlineMarkdown(h3[1])}
        </h3>
      );
      return;
    }

    const bq = trimmed.match(/^>\s+(.+)$/);
    if (bq) {
      flushList();
      elements.push(
        <blockquote
          key={`bq-${idx}`}
          className="border-l-2 border-[var(--line-2)] pl-3 text-xs italic text-[var(--ink-3)]"
        >
          {renderInlineMarkdown(bq[1])}
        </blockquote>
      );
      return;
    }

    const ul = trimmed.match(/^[-*+]\s+(.+)$/);
    if (ul) {
      if (listItems.length > 0 && listItems[0].ordered) flushList();
      listItems.push({ ordered: false, text: ul[1] });
      return;
    }

    const ol = trimmed.match(/^\d+\.\s+(.+)$/);
    if (ol) {
      if (listItems.length > 0 && !listItems[0].ordered) flushList();
      listItems.push({ ordered: true, text: ol[1] });
      return;
    }

    flushList();
    elements.push(
      <p key={`p-${idx}`} className="text-xs leading-relaxed text-[var(--ink-2)]">
        {renderInlineMarkdown(trimmed)}
      </p>
    );
  });

  flushList();

  return <div className="space-y-2">{elements}</div>;
}

export function PersonaKnowledgeModal({
  isOpen,
  onClose,
  draftPersona,
  onPersonaUpdated,
}: PersonaKnowledgeModalProps) {
  const [mounted, setMounted] = useState(false);
  const [activeTab, setActiveTab] = useState<"persona" | "knowledge">("persona");
  const [personaMode, setPersonaMode] = useState<"edit" | "preview">("edit");

  // Persona State
  const [persona, setPersona] = useState<OwnerPersona | null>(null);
  const [personaContent, setPersonaContent] = useState("");
  const [uploadedFilename, setUploadedFilename] = useState<string | null>(null);
  const [isLoadingPersona, setIsLoadingPersona] = useState(false);
  const [isSavingPersona, setIsSavingPersona] = useState(false);
  const [personaSaveMsg, setPersonaSaveMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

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
    setUploadedFilename(null);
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

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      if (!text.trim()) {
        setPersonaSaveMsg({ type: "error", text: "Uploaded file is empty." });
        return;
      }
      setPersonaContent(text);
      setUploadedFilename(file.name);
      setPersonaSaveMsg({
        type: "success",
        text: `Loaded "${file.name}". Review in Edit or Preview, then click Save Persona.`,
      });
    } catch {
      setPersonaSaveMsg({ type: "error", text: "Failed to read the selected .md file." });
    } finally {
      e.target.value = "";
    }
  };

  const handleSavePersona = async () => {
    if (!personaContent.trim()) return;
    setIsSavingPersona(true);
    setPersonaSaveMsg(null);
    try {
      const nextFilename = uploadedFilename || persona?.filename || undefined;
      const rawName = persona?.name || draftPersona?.name;
      const cleanName = rawName && !rawName.includes("(mock persona)") ? rawName : "Harjot Singh";
      const res = await saveOwnerPersona({
        content: personaContent.trim(),
        name: cleanName,
        filename: nextFilename,
      });
      if ("error" in res) {
        setPersonaSaveMsg({ type: "error", text: res.error || "Failed to save persona." });
      } else if (res.persona) {
        setPersona(res.persona);
        setPersonaContent(res.persona.content);
        setUploadedFilename(null);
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
        setUploadedFilename(null);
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

  const rawPersonaName = draftPersona?.actingAs || persona?.name?.replace(/\.md$/i, "") || "Harjot Singh";
  const actingAsName = rawPersonaName.includes("(mock persona)") ? "Harjot Singh" : rawPersonaName;
  const versionNum = persona?.version ?? draftPersona?.version ?? 1;
  const activeFilename = uploadedFilename || persona?.filename || persona?.name || "persona.md";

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
    <div className="fixed inset-0 z-[100] flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/40 backdrop-blur-[2px] transition-opacity">
      {/* Click outside backdrop */}
      <div className="absolute inset-0" onClick={onClose} aria-hidden="true" />

      {/* Main dialog container - strictly light theme CSS variables */}
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="persona-modal-title"
        className={cn(
          "relative z-10 w-full sm:max-w-2xl bg-[var(--pane)] border border-[var(--line)]",
          "rounded-t-2xl sm:rounded-xl shadow-2xl flex flex-col max-h-[90vh] sm:max-h-[82vh] overflow-hidden text-[var(--ink)]"
        )}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 sm:px-5 py-3.5 border-b border-[var(--line)] bg-[var(--bg)] shrink-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-[var(--pane)] border border-[var(--line)] flex items-center justify-center shrink-0">
              <UserCheck className="w-4 h-4 text-[var(--ink-2)]" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h3 id="persona-modal-title" className="text-sm font-semibold text-[var(--ink)] truncate">
                  Acting as {actingAsName}
                </h3>
                <span className="text-[10.5px] font-mono px-1.5 py-0.5 rounded bg-[var(--selected)] text-[var(--ink-2)] border border-[var(--line)] shrink-0">
                  v{versionNum}
                </span>
              </div>
              <p className="text-[11.5px] text-[var(--ink-3)] truncate">
                {activeFilename} · AI writing voice & knowledge base
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-7 h-7 rounded-md inline-flex items-center justify-center text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] transition-colors cursor-pointer"
            aria-label="Close dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Navigation Tabs */}
        <div className="flex items-center justify-between gap-2 px-4 sm:px-5 pt-2 border-b border-[var(--line)] bg-[var(--pane)] shrink-0">
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setActiveTab("persona")}
              className={cn(
                "flex items-center gap-1.5 px-3 py-2 text-xs font-medium border-b-2 transition-colors cursor-pointer",
                activeTab === "persona"
                  ? "border-[var(--ink)] text-[var(--ink)] font-semibold"
                  : "border-transparent text-[var(--ink-3)] hover:text-[var(--ink)]"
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
                  ? "border-[var(--ink)] text-[var(--ink)] font-semibold"
                  : "border-transparent text-[var(--ink-3)] hover:text-[var(--ink)]"
              )}
            >
              <BookOpen className="w-3.5 h-3.5" />
              <span>Knowledge Base ({documents.length})</span>
            </button>
          </div>
        </div>

        {/* Tab 1: AI Writing Persona */}
        {activeTab === "persona" && (
          <div className="p-4 sm:p-5 flex-1 overflow-y-auto space-y-3">
            {/* Persona Action Bar: Edit / Preview toggle + Upload .md */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="inline-flex items-center rounded-lg border border-[var(--line)] bg-[var(--bg)] p-0.5">
                <button
                  type="button"
                  onClick={() => setPersonaMode("edit")}
                  className={cn(
                    "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11.5px] font-medium transition-colors cursor-pointer",
                    personaMode === "edit"
                      ? "bg-[var(--pane)] text-[var(--ink)] shadow-2xs font-semibold"
                      : "text-[var(--ink-3)] hover:text-[var(--ink)]"
                  )}
                >
                  <PenLine className="w-3 h-3" />
                  <span>Edit</span>
                </button>
                <button
                  type="button"
                  onClick={() => setPersonaMode("preview")}
                  className={cn(
                    "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[11.5px] font-medium transition-colors cursor-pointer",
                    personaMode === "preview"
                      ? "bg-[var(--pane)] text-[var(--ink)] shadow-2xs font-semibold"
                      : "text-[var(--ink-3)] hover:text-[var(--ink)]"
                  )}
                >
                  <Eye className="w-3 h-3" />
                  <span>Preview</span>
                </button>
              </div>

              <div className="flex items-center gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".md,.markdown,.txt,text/markdown,text/plain"
                  onChange={handleFileUpload}
                  className="hidden"
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isLoadingPersona || isSavingPersona}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] text-[11.5px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] transition-colors cursor-pointer disabled:opacity-50"
                >
                  <Upload className="w-3 h-3" />
                  <span>Upload .md</span>
                </button>
                {persona?.updated_at && (
                  <span className="text-[11px] font-mono text-[var(--ink-3)] hidden sm:inline">
                    Updated {new Date(persona.updated_at).toLocaleDateString()}
                  </span>
                )}
              </div>
            </div>

            {isLoadingPersona ? (
              <div className="flex flex-col items-center justify-center py-12 text-[var(--ink-3)] space-y-2">
                <Loader2 className="w-5 h-5 animate-spin" />
                <span className="text-xs">Loading persona guidelines...</span>
              </div>
            ) : personaMode === "edit" ? (
              <div className="space-y-1.5">
                <textarea
                  value={personaContent}
                  onChange={(e) => setPersonaContent(e.target.value)}
                  placeholder="Enter persona guidelines, signature rules, and tone instructions..."
                  rows={11}
                  className={cn(
                    "w-full text-xs font-mono leading-relaxed p-3 rounded-lg resize-y",
                    "bg-[var(--bg)] border border-[var(--line)]",
                    "text-[var(--ink)] placeholder:text-[var(--ink-3)]",
                    "focus:outline-none focus:border-[var(--ink-2)]"
                  )}
                />
                <div className="flex items-center justify-between text-[11px] text-[var(--ink-3)]">
                  <span>
                    {personaContent.length}
                    {persona?.max_chars ? ` / ${persona.max_chars}` : ""} characters
                  </span>
                  <span>Markdown (.md) supported</span>
                </div>
              </div>
            ) : (
              <div className="p-3.5 rounded-lg border border-[var(--line)] bg-[var(--bg)] max-h-[44vh] overflow-y-auto">
                <MarkdownPreview content={personaContent} />
              </div>
            )}

            {personaSaveMsg && (
              <div className="px-3 py-2 rounded-lg text-xs flex items-center gap-2 border border-[var(--line)] bg-[var(--selected)] text-[var(--ink)]">
                {personaSaveMsg.type === "success" ? (
                  <Check className="w-3.5 h-3.5 text-[var(--ink-2)] shrink-0" />
                ) : (
                  <X className="w-3.5 h-3.5 text-[var(--ink-2)] shrink-0" />
                )}
                <span>{personaSaveMsg.text}</span>
              </div>
            )}
          </div>
        )}

        {/* Tab 2: Knowledge Base Documents (Clean unboxed divided list) */}
        {activeTab === "knowledge" && (
          <div className="p-4 sm:p-5 flex-1 overflow-y-auto space-y-3">
            {/* Search filter */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[var(--ink-3)]" />
              <input
                type="text"
                value={docsSearch}
                onChange={(e) => setDocsSearch(e.target.value)}
                placeholder="Filter contracts, house rules, and reference files..."
                className={cn(
                  "w-full h-8 pl-8 pr-3 text-xs rounded-lg",
                  "bg-[var(--bg)] border border-[var(--line)]",
                  "text-[var(--ink)] placeholder:text-[var(--ink-3)]",
                  "focus:outline-none focus:border-[var(--ink-2)]"
                )}
              />
            </div>

            {/* List */}
            {isLoadingDocs ? (
              <div className="flex flex-col items-center justify-center py-12 text-[var(--ink-3)] space-y-2">
                <Loader2 className="w-5 h-5 animate-spin" />
                <span className="text-xs">Loading knowledge documents...</span>
              </div>
            ) : filteredDocs.length === 0 ? (
              <div className="text-center py-10 text-xs text-[var(--ink-3)] space-y-1">
                <p>No documents found matching your filter.</p>
                <p className="text-[11px]">
                  Documents added to your knowledge base are automatically indexed for draft generation.
                </p>
              </div>
            ) : (
              <div className="divide-y divide-[var(--line)] max-h-[46vh] overflow-y-auto pr-1">
                {filteredDocs.map((doc) => (
                  <div
                    key={doc.id}
                    className="py-2.5 first:pt-1 last:pb-1 flex items-start justify-between gap-2"
                  >
                    <div className="flex items-start gap-2 min-w-0">
                      <FileText className="w-3.5 h-3.5 text-[var(--ink-3)] shrink-0 mt-0.5" />
                      <div className="min-w-0">
                        <h4 className="text-xs font-semibold text-[var(--ink)] truncate">
                          {doc.title || "Untitled Document"}
                        </h4>
                        {doc.summary && (
                          <p className="text-[11px] text-[var(--ink-2)] line-clamp-2 mt-0.5">
                            {doc.summary}
                          </p>
                        )}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      {doc.doc_type && (
                        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--selected)] text-[var(--ink-2)]">
                          {doc.doc_type.replace(/_/g, " ")}
                        </span>
                      )}
                      {doc.drive_url && (
                        <a
                          href={doc.drive_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="text-[var(--ink-3)] hover:text-[var(--ink)] p-0.5"
                          title="Open document"
                        >
                          <ExternalLink className="w-3 h-3" />
                        </a>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Footer Actions */}
        <div className="flex items-center justify-between px-4 sm:px-5 py-3 border-t border-[var(--line)] bg-[var(--bg)] shrink-0">
          <div className="flex items-center gap-2">
            {activeTab === "persona" ? (
              <button
                type="button"
                onClick={handleResetPersona}
                disabled={isSavingPersona || isLoadingPersona}
                className="inline-flex items-center gap-1 text-[11px] text-[var(--ink-3)] hover:text-[var(--ink)] transition-colors disabled:opacity-50 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Reset default</span>
              </button>
            ) : (
              <a
                href="/knowledge"
                className="inline-flex items-center gap-1 text-[11px] text-[var(--ink-3)] hover:text-[var(--ink)] transition-colors"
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
              className="px-3 py-1.5 rounded-lg text-xs font-medium text-[var(--ink-2)] hover:bg-[var(--selected)] transition-colors cursor-pointer"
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
                  "bg-[var(--btn-bg)] text-[var(--btn-fg)] hover:opacity-90",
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
