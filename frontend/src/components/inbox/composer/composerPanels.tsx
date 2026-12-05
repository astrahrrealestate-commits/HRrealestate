"use client";

import React from "react";
import { Check, RotateCcw, ArrowRight, X, Loader2, Sparkles, FileText, Mic, MicOff } from "lucide-react";
import { AstraIcon } from "@/components/ui/AstraBrand";
import { DraftSourcesToggle } from "@/components/inbox/DraftSourcesToggle";
import { cn } from "@/lib/utils";
import type { ComposerController } from "./useComposer";

/** The AI enhance status line: preview (keep / discard), applied (undo), draft notes or why no draft was made. */
export function renderEnhanceStatusBanner(c: ComposerController) {
  const { key, draftHoldReason, enhanceSession, isCommittingEnhance, hasDraft, activeDraft, handleCommitEnhance, handleDiscardEnhance, handleUndoCommittedEnhance } = c;
    if (enhanceSession?.threadKey === key) {
      const isPreview = enhanceSession.status === "preview";
      return (
        <div
          className={cn(
            "flex items-center justify-between gap-2 px-3 py-1.5 rounded-xl border text-[11.5px]",
            isPreview
              ? "bg-[#EFF6FF] border-[#BFDBFE] text-[#1E3A8A]"
              : "bg-[var(--bg)] border-[var(--line)] text-[var(--ink-2)]"
          )}
        >
          <span className="inline-flex items-center gap-1.5 font-medium min-w-0 truncate">
            {isPreview ? <Sparkles className="w-3.5 h-3.5 text-[#1a73e8] shrink-0" /> : <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0" />}
            <span className="truncate">
              {isPreview ? "Previewing AI enhancement (saved draft unchanged)" : "Enhanced draft saved"}
            </span>
          </span>
          <div className="flex items-center gap-1.5 shrink-0">
            {isPreview ? (
              <>
                <button
                  type="button"
                  onClick={() => void handleCommitEnhance()}
                  disabled={isCommittingEnhance}
                  className="px-2 py-0.5 rounded-md bg-[#1a73e8] text-white font-semibold hover:bg-[#1557b0] disabled:opacity-50 cursor-pointer"
                >
                  {isCommittingEnhance ? "Saving..." : "Keep draft"}
                </button>
                <button
                  type="button"
                  onClick={handleDiscardEnhance}
                  disabled={isCommittingEnhance}
                  className="px-2 py-0.5 rounded-md border border-[var(--line)] bg-[var(--pane)] text-[var(--ink-2)] hover:text-[var(--ink)] font-medium cursor-pointer"
                >
                  Discard
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => void handleUndoCommittedEnhance()}
                disabled={isCommittingEnhance}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md border border-[var(--line)] bg-[var(--pane)] text-[var(--ink-2)] hover:text-[var(--ink)] font-medium cursor-pointer disabled:opacity-50"
              >
                <RotateCcw className="w-3 h-3" />
                <span>{isCommittingEnhance ? "Restoring..." : "Undo enhance"}</span>
              </button>
            )}
          </div>
        </div>
      );
    }
    if (hasDraft && activeDraft?.notes && activeDraft.notes.length > 0) {
      return (
        <div role="note" className="px-3 py-1.5 rounded-xl border border-amber-500/30 bg-amber-500/8 text-[11.5px] text-amber-800 dark:text-amber-200">
          {activeDraft.notes.join(" ")}
        </div>
      );
    }
    if (!hasDraft && draftHoldReason) {
      return (
        <div className="px-3 py-1.5 rounded-xl border border-amber-500/30 bg-amber-500/8 text-[11.5px] text-amber-800 dark:text-amber-200">
          No auto-draft pre-filled: {draftHoldReason}
        </div>
      );
    }
    return null;
}

/** Uploaded attachment chips, the upload spinner and the last upload error. */
export function renderAttachmentChips(c: ComposerController) {
  const { activeChannel, attachments, setAttachments, isUploadingAttachment, attachError } = c;
    if (attachments.length === 0 && !attachError && !isUploadingAttachment) return null;
    return (
      <div className="flex flex-wrap items-center gap-1.5 px-3 pb-2">
        {attachments.map((att) => (
          <span
            key={att.attachmentId}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-[var(--line)] bg-[var(--bg)] text-[11px] text-[var(--ink)] shadow-2xs"
            title={`${att.filename} (${Math.max(1, Math.round(att.sizeBytes / 1024))} KB) · Synced to Drive`}
          >
            <FileText className="w-3 h-3 text-[#1a73e8] shrink-0" />
            <span className="truncate max-w-[160px] font-medium">{att.filename}</span>
            {activeChannel === "whatsapp" && !att.whatsappAllowed && (
              <span className="text-[10px] text-amber-600 font-semibold">(Too large for WA)</span>
            )}
            <button
              type="button"
              onClick={() =>
                setAttachments((prev) => prev.filter((item) => item.attachmentId !== att.attachmentId))
              }
              aria-label={`Remove ${att.filename}`}
              className="p-0.5 rounded-full hover:bg-[var(--selected)] text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          </span>
        ))}
        {isUploadingAttachment && (
          <span className="inline-flex items-center gap-1 text-[11px] text-[#1a73e8] font-medium px-2 py-0.5">
            <Loader2 className="w-3 h-3 animate-spin" />
            <span>Uploading to Drive &amp; thread...</span>
          </span>
        )}
        {attachError && <span className="text-[11px] text-red-600 font-medium">{attachError}</span>}
      </div>
    );
}

/** The Enhance / Create AI Draft prompt with quick chips. */
export function renderEnhanceBar(c: ComposerController, compact = false) {
  const {
    key,
    caseId,
    content,
    enhancePrompt,
    setEnhancePrompt,
    isEnhancing,
    enhanceError,
    setEnhanceError,
    lastEnhance,
    setLastEnhance,
    enhanceTextareaRef,
    handleFocusField,
    editContent,
    hasDraft,
    currentSources,
    handleEnhance,
    isListening,
    speechLang,
    handleToggleVoice,
  } = c;
  if (!caseId && !key) return null;

  const chips = hasDraft
    ? (["Shorter", "Warmer", "More formal", "Add a deadline"] as const)
    : (["Follow-up", "Request info", "Confirm inspection"] as const);

  if (!compact) {
    return (
      <div className="space-y-2">
        <div className="rounded-xl border border-[var(--line)] bg-[var(--pane)] focus-within:border-[#0F172A]/40 px-3 py-1.5 flex items-center gap-2 transition-colors">
          <AstraIcon className="w-4 h-4 text-[var(--ink-2)] shrink-0" />
          <textarea
            ref={enhanceTextareaRef}
            rows={1}
            value={enhancePrompt}
            onFocus={() => handleFocusField("prompt")}
            onChange={(e) => {
              setEnhancePrompt(e.target.value);
              setEnhanceError(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleEnhance();
              }
            }}
            placeholder={
              !hasDraft
                ? "Ask Astra to draft a reply, for example: confirm plumber visit"
                : "Ask Astra to change this draft, for example: make it shorter"
            }
            disabled={isEnhancing}
            className="flex-1 min-w-0 min-h-[24px] max-h-[96px] bg-transparent text-[13px] leading-snug py-0.5 text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none resize-none overflow-y-auto"
          />
          <button
            type="button"
            onClick={() => {
              handleFocusField("prompt");
              handleToggleVoice();
            }}
            className={cn(
              "p-1.5 rounded-lg transition-colors cursor-pointer shrink-0",
              isListening
                ? "bg-[#1a73e8] text-white animate-pulse"
                : "text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)]"
            )}
            title={
              isListening
                ? "Listening... click to stop"
                : `Dictate (${speechLang === "nl" ? "Dutch" : "English"})`
            }
            aria-label="Voice input"
          >
            {isListening ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => void handleEnhance()}
            disabled={isEnhancing}
            className="px-3.5 py-1.5 rounded-lg text-[12px] font-semibold bg-[#0F172A] hover:bg-[#1E293B] text-white disabled:opacity-45 cursor-pointer inline-flex items-center gap-1.5 shrink-0 transition-colors"
          >
            {isEnhancing && <Loader2 className="w-3 h-3 animate-spin" />}
            <span>{isEnhancing ? (hasDraft ? "Applying..." : "Drafting...") : "Apply"}</span>
          </button>
        </div>

        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-1.5 flex-wrap min-w-0">
            {chips.map((chip) => (
              <button
                key={chip}
                type="button"
                disabled={isEnhancing}
                onClick={() => void handleEnhance(chip)}
                className="text-[12px] font-medium px-3 py-1 rounded-full bg-[#F1F5F9] hover:bg-[#E2E8F0] text-[var(--ink-2)] hover:text-[var(--ink)] cursor-pointer whitespace-nowrap transition-colors disabled:opacity-50"
              >
                {chip}
              </button>
            ))}
            {lastEnhance && content === lastEnhance.to && (
              <button
                type="button"
                onClick={() => {
                  editContent(lastEnhance.from);
                  setLastEnhance(null);
                }}
                className="text-[11.5px] text-[var(--ink-3)] underline hover:text-[var(--ink)] cursor-pointer shrink-0 ml-1"
              >
                Undo enhance
              </button>
            )}
          </div>
          {enhanceError && <span className="text-[11.5px] text-red-600 font-medium">{enhanceError}</span>}
        </div>
      </div>
    );
  }

  return (
      <div
        className="rounded-xl border border-[var(--line)]/80 bg-[var(--bg)]/70 focus-within:border-[#1a73e8] focus-within:bg-[var(--pane)] transition-all space-y-1.5 px-2.5 py-2"
      >
        <div className="flex items-start gap-2 w-full">
          <Sparkles className="w-3.5 h-3.5 text-[#1a73e8] shrink-0 mt-1" />
          <textarea
            ref={enhanceTextareaRef}
            rows={1}
            value={enhancePrompt}
            onFocus={() => handleFocusField("prompt")}
            onChange={(e) => {
              setEnhancePrompt(e.target.value);
              setEnhanceError(null);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void handleEnhance();
              }
            }}
            placeholder={
              !hasDraft
                ? "Optional instructions (or leave blank to auto-draft)..."
                : "Enhance draft (e.g. shorter, check lease)..."
            }
            disabled={isEnhancing}
            className="w-full min-h-[24px] max-h-[120px] bg-transparent text-[12.5px] leading-snug py-0.5 text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none resize-none overflow-y-auto"
          />
        </div>

        <div className="flex items-center justify-between gap-2 flex-wrap pt-0.5">
          <div className="flex items-center gap-1 flex-wrap min-w-0">
            {!enhancePrompt.trim() && !isEnhancing && (
              <>
                {chips.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    onClick={() => void handleEnhance(chip)}
                    className="text-[10.5px] font-medium px-2 py-0.5 rounded-full border border-[var(--line)] bg-[var(--bg)] hover:bg-[var(--selected)] text-[var(--ink-2)] hover:text-[var(--ink)] cursor-pointer whitespace-nowrap"
                  >
                    {chip}
                  </button>
                ))}
              </>
            )}
            {enhanceError && <span className="text-[11px] text-red-600 font-medium">{enhanceError}</span>}
            {!enhanceError && currentSources.length > 0 && (
              <DraftSourcesToggle sources={currentSources} />
            )}
            {lastEnhance && content === lastEnhance.to && (
              <button
                type="button"
                onClick={() => {
                  editContent(lastEnhance.from);
                  setLastEnhance(null);
                }}
                className="text-[11px] text-[var(--ink-3)] underline hover:text-[var(--ink)] cursor-pointer shrink-0 ml-1"
              >
                Undo enhance
              </button>
            )}
          </div>

          <div className="flex items-center gap-1.5 shrink-0 ml-auto">
            <button
              type="button"
              onClick={() => void handleEnhance()}
              disabled={isEnhancing}
              className="px-2.5 py-1 rounded-lg text-[11px] font-semibold bg-[#1a73e8] text-white hover:bg-[#1557b0] disabled:opacity-45 cursor-pointer inline-flex items-center gap-1 shrink-0"
            >
              {isEnhancing ? <Loader2 className="w-3 h-3 animate-spin" /> : <ArrowRight className="w-3 h-3" />}
              <span>{isEnhancing ? (hasDraft ? "Enhancing..." : "Drafting...") : (hasDraft ? "Apply" : "Create AI Draft")}</span>
            </button>
          </div>
        </div>
      </div>
  );
}
