"use client";

import React from "react";
import { ChevronDown, Forward, Loader2, Maximize2, MessageSquare, Paperclip, X } from "lucide-react";
import { AstraIcon } from "@/components/ui/AstraBrand";
import { DraftChecksBanner } from "@/components/inbox/DraftChecksBanner";
import { cn } from "@/lib/utils";
import { renderEnhanceStatusBanner, renderEnhanceBar, renderAttachmentChips } from "./composerPanels";
import { DesktopActionRow } from "./DesktopActionRow";
import { getDraftKey } from "./composerUtils";
import { ComposerRecipientHeader } from "./RecipientHeader";
import { SignatureControl } from "./SignatureControl";
import type { ComposerController } from "./useComposer";

/** Desktop, expanded: unified bordered draft card matching the Astra draft specification. */
export function DesktopReplyPanel({ c }: { c: ComposerController }) {
  const {
    t,
    className,
    key,
    caseId,
    replyingTo,
    onClearReplyingTo,
    content,
    selectedDraftId,
    activeChannel,
    collapseDesktopReply,
    desktopTextareaRef,
    handleFocusField,
    effectiveDrafts,
    editContent,
    selectDraft,
    handleAccept,
    handleOpenFullEdit,
    handleSendNormal,
    hasDraft,
    hasPendingAiDraft,
    activeCommitments,
    activeChecks,
    currentSources,
    isDraggingFile,
    setIsDraggingFile,
    handleFilesSelected,
    fileInputRef,
    isUploadingAttachment,
    composeMode,
    switchComposeMode,
    draftSourceLang,
    previewLang,
    isPreviewingTranslation,
    previewTranslationText,
    previewTranslationLoading,
    previewTranslationFailed,
    handleSelectPreviewLang,
    signatureEnabled,
    setSignatureEnabled,
    signatureText,
    setSignatureText,
    suggestedSignature,
  } = c;

  const isGmail = activeChannel === "gmail";
  const isForward = composeMode === "forward";

  return (
    <div
      className={cn(
        "hidden sm:flex shrink-0 px-4 sm:px-6 pt-2 pb-[max(1.25rem,env(safe-area-inset-bottom))] bg-transparent flex-col select-none",
        className
      )}
    >
      <div className="w-full max-w-[760px] mx-auto">
        <div
          onDragOver={(e) => {
            if (!caseId && !key) return;
            if (e.dataTransfer?.types?.includes("Files")) {
              e.preventDefault();
              setIsDraggingFile(true);
            }
          }}
          onDragLeave={() => setIsDraggingFile(false)}
          onDrop={(e) => {
            setIsDraggingFile(false);
            if (!caseId && !key) return;
            if (e.dataTransfer?.files && e.dataTransfer.files.length > 0) {
              e.preventDefault();
              void handleFilesSelected(e.dataTransfer.files);
            }
          }}
          className={cn(
            "rounded-2xl border bg-[var(--pane)] shadow-[0_8px_28px_rgba(10,27,47,0.08)] transition-all overflow-hidden flex flex-col",
            isDraggingFile
              ? "border-[#1a73e8] ring-2 ring-[#1a73e8]/30 bg-[#EFF6FF]/30"
              : "border-[var(--line)]"
          )}
        >
          {/* Card Header: Astra draft + Draft 1/2 pills on left; NL/EN + Expand/Collapse on right */}
          <div className="px-4 py-2.5 border-b border-[var(--line)]/80 flex items-center justify-between gap-2 flex-wrap">
            <div className="flex items-center gap-2.5 flex-wrap min-w-0">
              {isForward ? (
                <span className="inline-flex items-center gap-1.5 text-[13px] font-semibold text-[var(--ink)]">
                  <Forward className="w-3.5 h-3.5 text-[var(--ink-2)]" />
                  <span>Forward message</span>
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-[13px] font-medium text-[var(--ink-2)] shrink-0">
                  {isGmail ? (
                    <AstraIcon className="w-3.5 h-3.5 text-[var(--ink-2)]" />
                  ) : (
                    <MessageSquare className="w-3.5 h-3.5 text-emerald-600" />
                  )}
                  <span>{hasDraft ? "Astra draft" : isGmail ? "Email reply" : "WhatsApp reply"}</span>
                </span>
              )}

              {!isForward && effectiveDrafts && effectiveDrafts.length > 0 && (
                <div className="flex items-center gap-1">
                  {effectiveDrafts.map((d, idx) => {
                    const draftKey = getDraftKey(d, idx);
                    const isSelected = selectedDraftId === draftKey;
                    return (
                      <button
                        key={`draft-${draftKey}`}
                        type="button"
                        onClick={() => selectDraft(d, idx)}
                        className={cn(
                          "px-2.5 py-1 rounded-lg text-[12px] transition-colors cursor-pointer whitespace-nowrap",
                          isSelected
                            ? "border border-[var(--line)] bg-[var(--pane)] text-[var(--ink)] font-semibold shadow-2xs"
                            : "text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/50 font-medium"
                        )}
                        title={d.text}
                      >
                        {`Draft ${idx + 1}`}
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              {!isForward && (
                <div
                  role="group"
                  aria-label="Draft language preview"
                  className="inline-flex items-center rounded-lg border border-[var(--line)] p-0.5 bg-[var(--pane)]"
                >
                  {(["nl", "en"] as const).map((lang) => {
                    const active = previewLang === lang;
                    return (
                      <button
                        key={lang}
                        type="button"
                        aria-pressed={active}
                        onClick={() => void handleSelectPreviewLang(lang)}
                        title={
                          lang === draftSourceLang
                            ? `Show editable ${lang.toUpperCase()} draft`
                            : `Preview ${lang.toUpperCase()} translation`
                        }
                        className={cn(
                          "px-2.5 py-0.5 rounded-md text-[11.5px] font-semibold transition-colors cursor-pointer uppercase",
                          active
                            ? "bg-[#0F172A] text-white"
                            : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                        )}
                      >
                        {lang.toUpperCase()}
                      </button>
                    );
                  })}
                </div>
              )}

              <button
                type="button"
                onClick={handleOpenFullEdit}
                className="p-1.5 rounded-lg hover:bg-[var(--selected)] text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer transition-colors"
                title="Expand reply window"
                aria-label="Expand reply window"
              >
                <Maximize2 className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={collapseDesktopReply}
                className="p-1.5 rounded-lg hover:bg-[var(--selected)] text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer transition-colors"
                title="Collapse reply box"
                aria-label="Collapse reply box"
              >
                <ChevronDown className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Scrollable middle area so long emails/quotes never overflow the viewport */}
          <div className="max-h-[44vh] overflow-y-auto">
            {/* Inline To / Cc / Bcc (+ Subject when forwarding) */}
            <ComposerRecipientHeader
              c={c}
              inlineAllFields={isGmail}
              className="px-4 border-b border-[var(--line)]/70"
            />

            {replyingTo && !isForward && (
              <div className="mx-4 mt-2.5 flex items-start justify-between gap-2 p-2 px-3 rounded-xl bg-[var(--selected)] border-l-2 border-l-[var(--accent)] border border-[var(--line)] text-xs">
                <div className="min-w-0">
                  <span className="font-semibold text-[var(--ink)] block truncate">
                    Replying to {replyingTo.sender}:
                  </span>
                  <p className="text-[var(--ink-2)] truncate line-clamp-1 italic text-[11.5px]">
                    &ldquo;{replyingTo.text}&rdquo;
                  </p>
                </div>
                {onClearReplyingTo && (
                  <button
                    type="button"
                    onClick={onClearReplyingTo}
                    className="p-1 rounded text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--pane)] shrink-0 cursor-pointer"
                    title="Cancel quote"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            )}

            {/* Draft Body or Translation Preview */}
            {isPreviewingTranslation ? (
              <div className="px-4 py-3 space-y-2 min-h-[120px]">
                <div className="flex items-center justify-between gap-2 text-[11.5px] text-[var(--ink-3)]">
                  <span>
                    {previewLang === "en"
                      ? "English preview (your Dutch draft will be sent)"
                      : "Nederlandse voorvertoning (Engelse tekst wordt verzonden)"}
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleSelectPreviewLang(draftSourceLang)}
                    className="font-semibold text-[#1a73e8] hover:underline cursor-pointer"
                  >
                    Edit {draftSourceLang.toUpperCase()} draft
                  </button>
                </div>
                <div className="text-[13.5px] leading-relaxed text-[var(--ink)] whitespace-pre-wrap select-text">
                  {previewTranslationLoading
                    ? "Translating..."
                    : previewTranslationFailed
                      ? "Translation is not available right now."
                      : previewTranslationText || "No translation available."}
                </div>
              </div>
            ) : (
              <textarea
                ref={desktopTextareaRef}
                rows={5}
                value={content}
                onFocus={() => handleFocusField("draft")}
                onChange={(e) => editContent(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (isGmail ? (e.metaKey || e.ctrlKey) : !e.shiftKey)) {
                    e.preventDefault();
                    if (isForward || !hasDraft) {
                      handleSendNormal();
                    } else {
                      handleAccept();
                    }
                  }
                }}
                placeholder={
                  isForward
                    ? "Add a note above the forwarded message... (⌘/Ctrl+Enter to send)"
                    : isGmail
                      ? "Type an email reply... (⌘/Ctrl+Enter to send)"
                      : t("inbox.reply_placeholder", "Type a reply... (Press Enter to send)")
                }
                className="w-full min-h-[120px] text-[13.5px] px-4 py-3 bg-transparent border-0 text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none resize-y leading-relaxed select-text"
              />
            )}

            {/* Attachment Chips + Attach file & Signature controls */}
            {renderAttachmentChips(c)}
            {(caseId || key || isGmail) && (
              <div className="px-4 pb-2.5 flex items-center gap-3 flex-wrap">
                {(caseId || key) && (
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={isUploadingAttachment}
                    className="inline-flex items-center gap-1.5 text-[12.5px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] cursor-pointer disabled:opacity-60 py-0.5"
                  >
                    {isUploadingAttachment ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin text-[#1a73e8]" />
                    ) : (
                      <Paperclip className="w-3.5 h-3.5" />
                    )}
                    <span>{isUploadingAttachment ? "Uploading…" : "Attach file"}</span>
                  </button>
                )}
                {isGmail && (
                  <SignatureControl
                    enabled={signatureEnabled}
                    text={signatureText}
                    suggestedText={suggestedSignature}
                    onToggle={setSignatureEnabled}
                    onChangeText={setSignatureText}
                  />
                )}
              </div>
            )}
          </div>

          {/* Checks Banner + Enhance Bar + Footer */}
          <div className="px-4 pb-3.5 space-y-2.5">
            {!isForward && (
              <DraftChecksBanner
                checks={activeChecks}
                commitments={activeCommitments}
                sources={currentSources}
              />
            )}

            {!isForward && renderEnhanceStatusBanner(c)}
            {!isForward && renderEnhanceBar(c, false)}

            {isForward && (
              <div className="flex items-center justify-between text-[11.5px] text-[var(--ink-3)]">
                <span>Sends as a separate forwarded email (keeps the tenant reply draft untouched).</span>
                {hasPendingAiDraft && (
                  <button
                    type="button"
                    onClick={() => switchComposeMode("reply")}
                    className="font-semibold text-[#1a73e8] hover:underline cursor-pointer"
                  >
                    Back to draft
                  </button>
                )}
              </div>
            )}

            <DesktopActionRow c={c} />
          </div>
        </div>
      </div>
    </div>
  );
}
