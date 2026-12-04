"use client";

import React from "react";
import { ArrowRight, SlidersHorizontal, Loader2, UserCheck, Mic, MicOff, Sparkles, Paperclip } from "lucide-react";
import { AstraIcon } from "@/components/ui/AstraBrand";
import { DraftCommitments } from "@/components/inbox/DraftCommitments";
import { DraftSourcesToggle } from "@/components/inbox/DraftSourcesToggle";
import { cn } from "@/lib/utils";
import { renderEnhanceStatusBanner, renderEnhanceBar, renderAttachmentChips } from "./composerPanels";
import { getDraftKey } from "./composerUtils";
import type { ComposerController } from "./useComposer";

/** Mobile, collapsed: draft switcher pill and the single-line chat bar with send. */
export function MobileChatBar({ c }: { c: ComposerController }) {
  const { key, caseId, draftPersona, content, selectedDraftId, activeChannel, setExpandedDraftThreadKey, isEnhanceOpen, setIsEnhanceOpen, setIsPersonaModalOpen, mobileOpenPopover, setMobileOpenPopover, collapsedTextareaRef, enhanceTextareaRef, handleFocusField, isListening, speechLang, setSpeechLang, handleToggleVoice, effectiveDrafts, editContent, selectDraft, handleAccept, handleSendNormal, hasDraft, activeCommitments, currentSources, fileInputRef, isUploadingAttachment, setIsMobileEnOpen } = c;
  return (
          <>
            {(hasDraft || content.trim()) && (
              <div className="flex justify-center items-center gap-1.5 flex-wrap">
                {hasDraft && (
                  <div className="inline-flex items-center gap-1 max-w-full px-2 py-1 rounded-full bg-[#EFF6FF] border border-[#BFDBFE]/80 shadow-[0_2px_8px_rgba(26,115,232,0.08)] text-[11.5px] overflow-x-auto">
                    <AstraIcon className="w-3.5 h-3.5 text-[#1a73e8] shrink-0 ml-1" />
                    {effectiveDrafts && effectiveDrafts.length > 0 ? (
                      <div className="flex items-center gap-0.5 shrink-0">
                        {effectiveDrafts.map((d, idx) => {
                          const draftKey = getDraftKey(d, idx);
                          const isSelected = selectedDraftId === draftKey;
                          const label = `Draft ${idx + 1}`;
                          return (
                            <button
                              key={`mc-${draftKey}`}
                              type="button"
                              onClick={() => selectDraft(d, idx)}
                              className={cn(
                                "px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap transition-all cursor-pointer",
                                isSelected
                                  ? "bg-[#1a73e8] text-white shadow-2xs"
                                  : "text-[#1E293B] hover:bg-[#DBEAFE]"
                              )}
                            >
                              {label}
                            </button>
                          );
                        })}
                      </div>
                    ) : (
                      <span className="font-medium text-[#0F172A] px-1 whitespace-nowrap">
                        Astra draft ready
                      </span>
                    )}
                    <span className="text-[#94A3B8] px-0.5">·</span>
                    {draftPersona && (
                      <button
                        type="button"
                        onClick={() => setIsPersonaModalOpen(true)}
                        title={`Acting as ${draftPersona.actingAs} · ${draftPersona.name} v${draftPersona.version}. Click to view persona & knowledge base.`}
                        aria-label={`Acting as ${draftPersona.actingAs}`}
                        className="w-5 h-5 rounded-full bg-[var(--pane)] border border-[var(--line-2)] text-[var(--ink-2)] flex items-center justify-center shrink-0 hover:bg-[var(--selected)] hover:text-[var(--ink)] cursor-pointer transition-colors"
                      >
                        <UserCheck className="w-3 h-3 stroke-[2.2]" />
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setExpandedDraftThreadKey(key);
                        setIsMobileEnOpen(false);
                      }}
                      className="w-6 h-6 rounded-full inline-flex items-center justify-center text-[#1a73e8] hover:bg-[#DBEAFE] hover:text-[#1557b0] shrink-0 cursor-pointer transition-colors"
                      title="Open enhance bar, English translation, reject, and full editor"
                      aria-label="Draft options"
                    >
                      <SlidersHorizontal className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
                <DraftCommitments
                  commitments={activeCommitments}
                  dropUp={true}
                  align="left"
                  open={mobileOpenPopover === "commitments"}
                  onOpenChange={(v) => setMobileOpenPopover(v ? "commitments" : null)}
                />
                {hasDraft && (
                  <DraftSourcesToggle
                    sources={currentSources}
                    dropUp={true}
                    align="right"
                    open={mobileOpenPopover === "sources"}
                    onOpenChange={(v) => setMobileOpenPopover(v ? "sources" : null)}
                  />
                )}
              </div>
            )}

            {!hasDraft && (caseId || key) && !isEnhanceOpen && (
              <div className="flex justify-center">
                <button
                  type="button"
                  onClick={() => {
                    setIsEnhanceOpen(true);
                    setTimeout(() => enhanceTextareaRef.current?.focus(), 40);
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#EFF6FF] hover:bg-[#DBEAFE] border border-[#BFDBFE]/80 text-[11.5px] font-semibold text-[#1a73e8] transition-colors cursor-pointer"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Create AI Draft</span>
                </button>
              </div>
            )}

            {renderEnhanceStatusBanner(c)}

            {isEnhanceOpen && renderEnhanceBar(c, true)}

            {renderAttachmentChips(c)}

            {/* Single-Line / Auto-Growing WhatsApp-Style Chat Input Bar (Pre-filled with Draft 1 when available) */}
            <div className="flex items-end gap-2">
              {/* Mic + NL/EN Language Switcher */}
              <div className="relative shrink-0 flex items-center pb-0.5">
                <button
                  type="button"
                  onClick={() => handleToggleVoice()}
                  className={cn(
                    "w-9 h-9 rounded-full flex items-center justify-center transition-all cursor-pointer",
                    isListening
                      ? "bg-[#1a73e8] text-white shadow-[0_0_12px_rgba(26,115,232,0.65)] animate-pulse"
                      : "bg-[#F1F5F9] hover:bg-[#E2E8F0] text-[#0F172A]"
                  )}
                  title={isListening ? "Listening... tap to stop" : `Dictate (${speechLang === "nl" ? "Dutch" : "English"})`}
                  aria-label="Voice input"
                >
                  {isListening ? (
                    <MicOff className="w-4 h-4 stroke-[2.2] text-white" />
                  ) : (
                    <Mic className="w-4 h-4 stroke-[2]" />
                  )}
                </button>
                <button
                  type="button"
                  onClick={() => setSpeechLang((prev) => (prev === "nl" ? "en" : "nl"))}
                  className={cn(
                    "absolute -top-1 -right-1 px-1.5 py-0 rounded-full text-[9px] font-bold leading-[14px] shadow-2xs cursor-pointer",
                    speechLang === "nl"
                      ? "bg-[#1E293B] text-white"
                      : "bg-[#1a73e8] text-white"
                  )}
                  title={`Voice language: ${speechLang === "nl" ? "Dutch" : "English"} (tap to switch)`}
                >
                  {speechLang.toUpperCase()}
                </button>
              </div>

              {/* Unified Rounded Pill Input Pre-filled with Draft 1 + Attach + Embedded Channel Shortcut */}
              <div className="flex-1 min-w-0 flex items-end gap-1.5 bg-[#F1F5F9] border border-[#E2E8F0] focus-within:border-[#1a73e8] focus-within:bg-white rounded-[20px] pl-3.5 pr-1.5 py-1.5 transition-colors">
                <textarea
                  ref={collapsedTextareaRef}
                  rows={1}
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
                  placeholder={activeChannel === "gmail" ? "Type a Gmail reply..." : "Type a WhatsApp reply..."}
                  className="w-full max-h-[180px] overflow-y-auto text-[14.5px] bg-transparent text-[var(--ink)] placeholder:text-[#94A3B8] focus:outline-none resize-none leading-[1.35] py-0.5"
                />

                {(caseId || key) && (
                  <button
                    type="button"
                    onClick={() => {
                      setIsEnhanceOpen((prev) => !prev);
                      setTimeout(() => enhanceTextareaRef.current?.focus(), 40);
                    }}
                    className={cn(
                      "w-7 h-7 rounded-full shrink-0 flex items-center justify-center transition-colors cursor-pointer mb-0.5",
                      isEnhanceOpen
                        ? "bg-[#1a73e8]/15 text-[#1a73e8]"
                        : "text-[#1a73e8] hover:bg-blue-50"
                    )}
                    title={hasDraft ? "Enhance draft" : "Create AI Draft"}
                    aria-label={hasDraft ? "Enhance draft" : "Create AI Draft"}
                  >
                    <Sparkles className="w-4 h-4 stroke-[2]" />
                  </button>
                )}

                {(caseId || key) && (
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    disabled={isUploadingAttachment}
                    className="w-7 h-7 rounded-full shrink-0 text-[#0F172A] hover:text-[#1a73e8] hover:bg-blue-50 flex items-center justify-center transition-colors cursor-pointer disabled:opacity-50 mb-0.5"
                    title="Attach file (uploads to Drive & sends with reply)"
                    aria-label="Attach file"
                  >
                    {isUploadingAttachment ? <Loader2 className="w-4 h-4 animate-spin" /> : <Paperclip className="w-4 h-4 stroke-[2]" />}
                  </button>
                )}

              </div>

              {/* Solid Blue Circular Send Arrow Button */}
              <button
                type="button"
                onClick={() => {
                  if (hasDraft) {
                    handleAccept();
                  } else {
                    handleSendNormal();
                  }
                }}
                disabled={!content.trim()}
                className={cn(
                  "w-9 h-9 rounded-full shrink-0 flex items-center justify-center transition-all mb-0.5",
                  content.trim()
                    ? "bg-[#1a73e8] hover:bg-[#1557b0] text-white shadow-xs cursor-pointer active:scale-95"
                    : "bg-[#1a73e8]/85 text-white/90 opacity-60 cursor-not-allowed"
                )}
                title={hasDraft ? "Accept & send draft" : "Send message"}
                aria-label={hasDraft ? "Accept & send draft" : "Send message"}
              >
                <ArrowRight className="w-4 h-4 stroke-[2.4]" />
              </button>
            </div>
          </>
  );
}
