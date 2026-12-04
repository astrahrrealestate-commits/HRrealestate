"use client";

import React from "react";
import { ChevronDown, MessageSquare, Mail, Maximize2, X, UserCheck } from "lucide-react";
import { TranslationToggle } from "@/components/inbox/TranslationToggle";
import { DraftCommitments } from "@/components/inbox/DraftCommitments";
import { DraftSourcesToggle } from "@/components/inbox/DraftSourcesToggle";
import { cn } from "@/lib/utils";
import { renderEnhanceStatusBanner, renderEnhanceBar, renderAttachmentChips } from "./composerPanels";
import { DesktopActionRow } from "./DesktopActionRow";
import { getDraftKey } from "./composerUtils";
import { ComposerRecipientHeader } from "./RecipientHeader";
import type { ComposerController } from "./useComposer";

/** Desktop, expanded: channel and draft tabs, the reply box with translation and attachments, enhance, actions. */
export function DesktopReplyPanel({ c }: { c: ComposerController }) {
  const { t, className, key, caseId, draftPersona, detectedLanguage, replyingTo, onClearReplyingTo, content, selectedDraftId, activeChannel, collapseDesktopReply, isEnhanceOpen, setIsPersonaModalOpen, desktopTextareaRef, handleFocusField, effectiveDrafts, editContent, selectDraft, handleAccept, handleOpenFullEdit, handleSendNormal, hasDraft, activeCommitments, currentSources, isDraggingFile, setIsDraggingFile, handleFilesSelected } = c;
  return (
        <div
          className={cn(
            "hidden sm:flex shrink-0 px-4 pt-1.5 pb-[max(1.25rem,env(safe-area-inset-bottom))] bg-transparent flex-col gap-2 select-none",
            className
          )}
        >
          {/* Clean Top Strip: Channel + Borderless Draft Tabs + Commitments + Persona + Ghost Controls */}
          <div className="flex items-center justify-between gap-2 flex-wrap text-xs text-[var(--ink-3)] px-1">
            <div className="flex items-center gap-2.5 flex-wrap min-w-0">
              {/* Locked Channel Label (borderless) */}
              <span className="inline-flex items-center gap-1.5 text-[11.5px] font-semibold text-[var(--ink-2)] shrink-0">
                {activeChannel === "gmail" ? (
                  <>
                    <Mail className="w-3.5 h-3.5 text-[var(--ink-3)]" />
                    <span>Gmail</span>
                  </>
                ) : (
                  <>
                    <MessageSquare className="w-3.5 h-3.5 text-emerald-600" />
                    <span>WhatsApp</span>
                  </>
                )}
              </span>

              {/* Clean Segmented AI Draft Tabs (no outer box) */}
              {effectiveDrafts && effectiveDrafts.length > 0 && (
                <div className="flex items-center gap-1">
                  {effectiveDrafts.map((d, idx) => {
                    const draftKey = getDraftKey(d, idx);
                    const isSelected = selectedDraftId === draftKey;
                    const label = `Draft ${idx + 1}`;
                    return (
                      <button
                        key={`draft-${draftKey}`}
                        type="button"
                        onClick={() => selectDraft(d, idx)}
                        className={cn(
                          "px-2.5 py-1 rounded-lg text-[11.5px] font-medium transition-colors cursor-pointer whitespace-nowrap",
                          isSelected
                            ? "bg-[var(--accent)]/12 text-[var(--accent-ink)] font-semibold"
                            : "text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/60"
                        )}
                        title={d.text}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              )}

              {/* Click-to-open floating Commitments pill (opens upward) */}
              <DraftCommitments commitments={activeCommitments} dropUp={true} align="left" />

              {/* Single unified See sources button for latest drafted message (opens downward so both can be open without overlapping) */}
              {hasDraft && (
                <DraftSourcesToggle sources={currentSources} dropUp={false} align="left" />
              )}
            </div>

            <div className="flex items-center gap-1 shrink-0">
              {effectiveDrafts && effectiveDrafts.length > 0 && draftPersona && (
                <button
                  type="button"
                  onClick={() => setIsPersonaModalOpen(true)}
                  title={`Drafted using "${draftPersona.name}" (v${draftPersona.version}). Click to view or edit persona & knowledge base.`}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] px-2 py-1 rounded-lg transition-colors whitespace-nowrap cursor-pointer"
                >
                  <UserCheck className="w-3 h-3 text-[var(--ink-2)] shrink-0" />
                  <span>Acting as <strong className="font-semibold text-[var(--ink)]">{draftPersona.actingAs}</strong></span>
                </button>
              )}
              {detectedLanguage && (
                <span
                  className="text-[10.5px] font-semibold text-[var(--ink-3)] px-1.5 py-0.5 rounded whitespace-nowrap"
                  title={detectedLanguage}
                >
                  {detectedLanguage.toLowerCase().includes("nl") || detectedLanguage.toLowerCase().includes("dutch")
                    ? "NL"
                    : detectedLanguage.toLowerCase().includes("en")
                      ? "EN"
                      : detectedLanguage}
                </span>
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

          {/* Floating Draft Writing + Translation Card (independently scrollable so nothing clips) */}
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
              "rounded-2xl border bg-[var(--pane)] shadow-[0_10px_30px_rgba(10,27,47,0.10)] focus-within:border-[var(--accent)] focus-within:ring-2 focus-within:ring-[var(--accent)]/15 transition-all max-h-[38vh] min-h-[112px] overflow-y-auto",
              isDraggingFile ? "border-[#1a73e8] ring-2 ring-[#1a73e8]/30 bg-[#EFF6FF]/30" : "border-[var(--line)]"
            )}
          >
            <ComposerRecipientHeader c={c} className="mx-3.5 pt-1 border-b border-[var(--line)]/70" />

            {replyingTo && (
              <div className="mx-3 mt-2.5 flex items-start justify-between gap-2 p-2 px-3 rounded-xl bg-[var(--selected)] border-l-2 border-l-[var(--accent)] border border-[var(--line)] text-xs">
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

            <textarea
              ref={desktopTextareaRef}
              rows={4}
              value={content}
              onFocus={() => handleFocusField("draft")}
              onChange={(e) => editContent(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && (activeChannel === "gmail" ? (e.metaKey || e.ctrlKey) : !e.shiftKey)) {
                  e.preventDefault();
                  if (hasDraft) {
                    handleAccept();
                  } else {
                    handleSendNormal();
                  }
                }
              }}
              placeholder={
                activeChannel === "gmail"
                  ? "Type an email reply... (⌘/Ctrl+Enter to send)"
                  : t("inbox.reply_placeholder", "Type a reply... (Press Enter to send)")
              }
              className="w-full min-h-[100px] text-[13.5px] px-3.5 py-2.5 bg-transparent border-0 text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none resize-y leading-relaxed"
            />

            <div className="px-3 pb-2">
              <TranslationToggle
                text={content}
                language={
                  effectiveDrafts.find((d) => d.text.trim() === content.trim())?.language
                  ?? (effectiveDrafts.some((d) => d.language === "nl") ? "nl" : undefined)
                }
                cachedEnglish={effectiveDrafts.find((d) => d.text.trim() === content.trim())?.englishMeaning}
                cachedDutch={effectiveDrafts.find((d) => d.text.trim() === content.trim())?.dutchMeaning}
                panelClassName="max-w-full max-h-[150px] overflow-y-auto"
              />
            </div>

            {renderAttachmentChips(c)}
          </div>

          {/* Floating Enhance / Redraft Prompt Bar (only open when Enhance button is clicked) */}
          {renderEnhanceStatusBanner(c)}
          {isEnhanceOpen && renderEnhanceBar(c, false)}

          <DesktopActionRow c={c} />
        </div>
  );
}
