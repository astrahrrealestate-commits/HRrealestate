"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  Check,
  Code2,
  Download,
  Eye,
  FileText,
  FileUp,
  Info,
  Loader2,
  RotateCcw,
  Save,
  ShieldCheck,
} from "lucide-react";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/utils";
import { DocumentLibrarySection } from "@/components/knowledge/DocumentLibrarySection";
import {
  getOwnerPersona,
  resetOwnerPersona,
  saveOwnerPersona,
  type OwnerPersona,
} from "@/lib/api";
import { useCachedState } from "@/hooks/useCachedState";

const ACCEPTED_EXTENSIONS = ".md,.markdown,.txt,text/markdown,text/plain";

function SimpleMarkdownPreview({ content }: { content: string }) {
  if (!content.trim()) {
    return (
      <div className="text-[var(--ink-3)] italic text-sm py-8 text-center">
        No content to preview.
      </div>
    );
  }

  return (
    <div className="prose prose-sm max-w-none text-[var(--ink)] space-y-3 leading-relaxed">
      {content.split("\n").map((line, idx) => {
        const trimmed = line.trim();
        if (trimmed.startsWith("# ")) {
          return (
            <h1 key={idx} className="text-xl font-heading font-bold text-[var(--ink)] mt-4 mb-2 pb-1 border-b border-[var(--line)]">
              {trimmed.slice(2)}
            </h1>
          );
        }
        if (trimmed.startsWith("## ")) {
          return (
            <h2 key={idx} className="text-base font-heading font-semibold text-[var(--ink)] mt-4 mb-1.5">
              {trimmed.slice(3)}
            </h2>
          );
        }
        if (trimmed.startsWith("### ")) {
          return (
            <h3 key={idx} className="text-sm font-heading font-semibold text-[var(--ink-2)] mt-3 mb-1">
              {trimmed.slice(4)}
            </h3>
          );
        }
        if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
          const parts = trimmed.slice(2).split(/(\*\*[^*]+\*\*)/g);
          return (
            <div key={idx} className="flex items-start gap-2 pl-2 text-[13.5px]">
              <span className="text-[var(--accent)] font-bold mt-1 text-xs">•</span>
              <span className="text-[var(--ink-2)]">
                {parts.map((part, pIdx) =>
                  part.startsWith("**") && part.endsWith("**") ? (
                    <strong key={pIdx} className="font-semibold text-[var(--ink)]">
                      {part.slice(2, -2)}
                    </strong>
                  ) : (
                    part
                  )
                )}
              </span>
            </div>
          );
        }
        if (trimmed === "") return <div key={idx} className="h-2" />;
        const parts = line.split(/(\*\*[^*]+\*\*)/g);
        return (
          <p key={idx} className="text-[13.5px] text-[var(--ink-2)]">
            {parts.map((part, pIdx) =>
              part.startsWith("**") && part.endsWith("**") ? (
                <strong key={pIdx} className="font-semibold text-[var(--ink)]">
                  {part.slice(2, -2)}
                </strong>
              ) : (
                part
              )
            )}
          </p>
        );
      })}
    </div>
  );
}

export function KnowledgeBasePanel() {
  const [persona, setPersona] = useCachedState<OwnerPersona | null>("knowledge.persona", null);
  const [text, setText] = useState(persona?.content ?? "");
  const shownText = useRef(persona?.content ?? "");
  const typedText = useRef(text);
  useEffect(() => {
    typedText.current = text;
  }, [text]);

  const [fileName, setFileName] = useState<string | undefined>();
  const [loading, setLoading] = useState(persona === null);
  const [busy, setBusy] = useState(false);
  const [activeTab, setActiveTab] = useState<"edit" | "preview">("edit");
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const applyPersona = (p: OwnerPersona) => {
    setPersona(p);
    setText(p.content);
    shownText.current = p.content;
    typedText.current = p.content;
    setFileName(undefined);
  };

  useEffect(() => {
    getOwnerPersona()
      .then((p) => {
        if (p) {
          if (typedText.current === shownText.current) applyPersona(p);
        } else {
          setMessage({
            kind: "error",
            text: "Could not load the persona document. Ensure backend services are running.",
          });
        }
      })
      .finally(() => setLoading(false));
  }, []);

  const limit = persona?.max_chars ?? 8000;
  const isDirty =
    persona !== null && (text.trim() !== persona.content.trim() || fileName !== undefined);
  const isTooLong = text.length > limit;

  const handleSave = async () => {
    setBusy(true);
    setMessage(null);
    const baseName = fileName ? fileName.replace(/\.[^.]+$/, "") : undefined;
    const result = await saveOwnerPersona({ content: text, name: baseName, filename: fileName });
    if ("persona" in result) {
      applyPersona(result.persona);
      setMessage({
        kind: "ok",
        text: `Saved persona v${result.persona.version}. Draft suggestions will use this immediately.`,
      });
    } else {
      setMessage({ kind: "error", text: result.error });
    }
    setBusy(false);
  };

  const handleReset = async () => {
    if (!window.confirm("Reset persona back to the default sample template? Unsaved edits will be replaced.")) {
      return;
    }
    setBusy(true);
    setMessage(null);
    const p = await resetOwnerPersona();
    if (p) {
      applyPersona(p);
      setMessage({ kind: "ok", text: "Reset successfully to default sample persona." });
    } else {
      setMessage({ kind: "error", text: "Could not reset persona template." });
    }
    setBusy(false);
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (file.size > 100_000) {
      setMessage({ kind: "error", text: "File is too large for a persona (max 8,000 characters)." });
      return;
    }
    const uploadedContent = await file.text();
    setText(uploadedContent);
    setFileName(file.name);
    setActiveTab("edit");
    setMessage({
      kind: "ok",
      text: `Loaded ${file.name}. Review below and click Save Changes to apply.`,
    });
  };

  const handleDownload = () => {
    const blob = new Blob([text], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fileName || "persona.md";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-6">
      <div className="bg-[var(--pane)] border border-[var(--line)] rounded-xl overflow-hidden">
        <div className="p-5 border-b border-[var(--line)] flex flex-col md:flex-row md:items-center md:justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="w-9 h-9 rounded-lg bg-[var(--selected)] border border-[var(--line)] flex items-center justify-center text-[var(--accent)] shrink-0 mt-0.5">
              <FileText className="w-4 h-4" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-sm font-semibold text-[var(--ink)]">
                  Writing Persona
                </h3>
                <span className="text-[11px] font-mono bg-[var(--selected)] text-[var(--ink-2)] px-2 py-0.5 rounded border border-[var(--line)]">
                  persona.md{persona ? ` · v${persona.version}` : ""}
                </span>
              </div>
              <p className="text-xs text-[var(--ink-3)] mt-1">
                Tone, greetings, Dutch vs. English formality, and sign-offs for message drafts.
              </p>
            </div>
          </div>

          <div className="flex items-center bg-[var(--bg)] border border-[var(--line)] rounded-lg p-1 shrink-0 self-start md:self-auto">
            <button
              type="button"
              onClick={() => setActiveTab("edit")}
              className={cn(
                "flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition-colors cursor-pointer",
                activeTab === "edit"
                  ? "bg-[var(--pane)] text-[var(--ink)] shadow-2xs border border-[var(--line)]"
                  : "text-[var(--ink-3)] hover:text-[var(--ink)] border border-transparent"
              )}
            >
              <Code2 className="w-3.5 h-3.5" />
              Editor
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("preview")}
              className={cn(
                "flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold transition-colors cursor-pointer",
                activeTab === "preview"
                  ? "bg-[var(--pane)] text-[var(--ink)] shadow-2xs border border-[var(--line)]"
                  : "text-[var(--ink-3)] hover:text-[var(--ink)] border border-transparent"
              )}
            >
              <Eye className="w-3.5 h-3.5" />
              Preview
            </button>
          </div>
        </div>

        {message && (
          <div
            className={cn(
              "px-5 py-3 border-b text-xs flex items-center justify-between gap-2",
              message.kind === "ok"
                ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-600 dark:text-emerald-300"
                : "bg-rose-500/10 border-rose-500/20 text-rose-600 dark:text-rose-300"
            )}
          >
            <div className="flex items-center gap-2">
              {message.kind === "ok" ? (
                <Check className="w-4 h-4 shrink-0 text-emerald-500" />
              ) : (
                <AlertCircle className="w-4 h-4 shrink-0 text-rose-500" />
              )}
              <span>{message.text}</span>
            </div>
            <button type="button" onClick={() => setMessage(null)} className="text-xs opacity-75 hover:opacity-100 cursor-pointer">
              Dismiss
            </button>
          </div>
        )}

        <div className="p-5">
          {loading ? (
            <div className="flex flex-col items-center justify-center py-16 text-[var(--ink-3)] space-y-3">
              <Loader2 className="w-6 h-6 animate-spin text-[var(--accent)]" />
              <span className="text-xs">Loading persona.md…</span>
            </div>
          ) : activeTab === "edit" ? (
            <div className="space-y-2.5">
              <textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                spellCheck={false}
                aria-label="Persona markdown editor"
                rows={14}
                className="w-full font-mono text-[13px] leading-relaxed p-4 rounded-xl border border-[var(--line)] bg-[var(--bg)] text-[var(--ink)] focus:outline-none focus:border-[var(--accent)] transition-colors resize-y min-h-[280px]"
                placeholder="# Enter persona markdown here..."
              />
              <div className="flex items-center justify-between text-[11px] text-[var(--ink-3)] px-1">
                <span>Markdown supported (`#`, `##`, `- bullets`, `**bold**`)</span>
                <span className={isTooLong ? "text-rose-500 font-semibold" : ""}>
                  {text.length.toLocaleString()} / {limit.toLocaleString()} chars
                </span>
              </div>
            </div>
          ) : (
            <div className="p-5 rounded-xl border border-[var(--line)] bg-[var(--bg)] min-h-[280px] overflow-y-auto">
              <SimpleMarkdownPreview content={text} />
            </div>
          )}
        </div>

        <div className="p-4 sm:px-5 bg-[var(--pane)] border-t border-[var(--line)] flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="primary"
              onClick={handleSave}
              disabled={busy || !isDirty || isTooLong || !text.trim()}
              className="inline-flex items-center gap-1.5 text-xs font-semibold"
            >
              {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
              <span>Save Changes</span>
            </Button>

            <input
              ref={fileInputRef}
              type="file"
              accept={ACCEPTED_EXTENSIONS}
              onChange={handleFileUpload}
              className="hidden"
            />
            <Button
              variant="secondary"
              onClick={() => fileInputRef.current?.click()}
              disabled={busy}
              className="inline-flex items-center gap-1.5 text-xs"
            >
              <FileUp className="w-3.5 h-3.5" />
              <span>Upload .md</span>
            </Button>

            <Button
              variant="secondary"
              onClick={handleDownload}
              disabled={busy || !text.trim()}
              className="inline-flex items-center gap-1.5 text-xs"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download</span>
            </Button>

            <Button
              variant="secondary"
              onClick={handleReset}
              disabled={busy || persona?.is_default}
              className="inline-flex items-center gap-1.5 text-xs text-[var(--ink-2)]"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Reset Sample</span>
            </Button>
          </div>

          <div className="flex items-center gap-1.5 text-[11px] text-[var(--ink-3)]">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" />
            <span>Drafts require manual approval before sending</span>
          </div>
        </div>
      </div>

      <div className="border border-[var(--line)] rounded-xl bg-[var(--pane)] p-4 sm:p-5 flex items-start gap-3 text-xs text-[var(--ink-2)]">
        <Info className="w-4 h-4 text-[var(--accent)] shrink-0 mt-0.5" />
        <p className="leading-relaxed">
          Whenever messages arrive via WhatsApp or Gmail, the draft assistant reads this persona file inside a protected prompt block to mirror your preferred tone and formality.
        </p>
      </div>

      <DocumentLibrarySection />
    </div>
  );
}
