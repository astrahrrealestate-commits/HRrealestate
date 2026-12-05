"use client";

import React from "react";
import { ChevronDown, Maximize2, X, Loader2, Mic, MicOff, Languages, Sparkles, Paperclip } from "lucide-react";
import { AstraIcon } from "@/components/ui/AstraBrand";
import { FlagUK, FlagNL } from "@/components/ui/FlagIcons";
import { Button } from "@/components/ui/Button";
import { DraftCommitments } from "@/components/inbox/DraftCommitments";
import { cn } from "@/lib/utils";
import { renderEnhanceStatusBanner, renderEnhanceBar, renderAttachmentChips } from "./composerPanels";
import { getDraftKey } from "./composerUtils";
import { SignatureControl } from "./SignatureControl";
import type { ComposerController } from "./useComposer";

/** Mobile, expanded: the draft editor sheet with enhance, English, reject and Accept & send. */
export function MobileDraftSheet({ c }: { c: ComposerController }) {
  const { key, caseId, content, selectedDraftId, activeChannel, setExpandedDraftThreadKey, isEnhanceOpen, setIsEnhanceOpen, mobileExpandedTextareaRef, enhanceTextareaRef, handleFocusField, isListening, speechLang, setSpeechLang, handleToggleVoice, effectiveDrafts, editContent, selectDraft, handleRejectClick, handleAccept, handleOpenFullEdit, activeCommitments, fileInputRef, isUploadingAttachment, isMobileEnOpen, mobileEnAvailable, mobileEnglishText, mobileEnLoading, mobileEnFailed, handleToggleMobileEn, signatureEnabled, setSignatureEnabled, signatureText, setSignatureText, suggestedSignature } = c;
  return (
          <div className="flex flex-col gap-2">
            {/* Slim Top Draft Toolbar: Draft Switcher Tabs + Enhance / EN / Reject / Expand / Collapse */}
            <div className="flex items-center justify-between gap-2">
              {effectiveDrafts && effectiveDrafts.length > 0 ? (
                <div className="flex items-center gap-1 overflow-x-auto max-w-full">
                  {effectiveDrafts.map((d, idx) => {
                    const draftKey = getDraftKey(d, idx);
                    const isSelected = selectedDraftId === draftKey;
                    const label = `Draft ${idx + 1}`;
                    return (
                      <button
                        key={`m-draft-${draftKey}`}
                        type="button"
                        onClick={() => selectDraft(d, idx)}
                        className={cn(
                          "px-2.5 py-1 rounded-lg text-[11.5px] font-medium whitespace-nowrap transition-colors cursor-pointer",
                          isSelected
                            ? "bg-[var(--accent)]/10 text-[var(--accent-ink)] font-semibold"
                            : "text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--bg)]"
                        )}
                      >
                        {label}
                      </button>
                    );
                  })}
                </div>
              ) : (
                <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--ink)]">
                  <AstraIcon className="w-3.5 h-3.5 text-[#1a73e8]" />
                  <span>Astra Draft</span>
                </span>
              )}

              <div className="flex items-center gap-0.5 shrink-0">
                <button
                  type="button"
                  onClick={() => {
                    setIsEnhanceOpen((prev) => !prev);
                    setTimeout(() => enhanceTextareaRef.current?.focus(), 40);
                  }}
                  className={cn(
                    "px-2 py-1 rounded-lg text-[11px] font-semibold transition-colors cursor-pointer inline-flex items-center gap-1",
                    isEnhanceOpen
                      ? "bg-[#1a73e8]/12 text-[#1a73e8]"
                      : "text-[var(--ink-2)] hover:bg-[var(--bg)]"
                  )}
                  title="Enhance or adjust draft"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Enhance</span>
                </button>
                {mobileEnAvailable && (
                  <button
                    type="button"
                    onClick={() => void handleToggleMobileEn()}
                    className={cn(
                      "px-1.5 py-1 rounded-lg text-[11px] font-bold transition-colors cursor-pointer inline-flex items-center gap-1",
                      isMobileEnOpen
                        ? "bg-[#1a73e8]/10 text-[#1a73e8]"
                        : "text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--bg)]"
                    )}
                    title="Show English translation"
                  >
                    <Languages className="w-3 h-3" />
                    <span>EN</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={handleRejectClick}
                  className="w-7 h-7 rounded-lg text-[var(--ink-3)] hover:text-red-600 hover:bg-red-50 flex items-center justify-center transition-colors cursor-pointer"
                  title="Reject draft"
                  aria-label="Reject draft"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={handleOpenFullEdit}
                  className="w-7 h-7 rounded-lg text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--bg)] flex items-center justify-center transition-colors cursor-pointer"
                  title="Full-screen editor"
                  aria-label="Expand full editor"
                >
                  <Maximize2 className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setExpandedDraftThreadKey(null)}
                  className="w-7 h-7 rounded-lg text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--bg)] flex items-center justify-center transition-colors cursor-pointer"
                  title="Collapse to chat bar"
                  aria-label="Collapse drafts"
                >
                  <ChevronDown className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Scrollable mobile draft + English translation container */}
            <div className="max-h-[40vh] overflow-y-auto space-y-2 pr-0.5">
              {isMobileEnOpen && (
                <div className="text-[11.5px] text-[var(--ink-2)] italic bg-[var(--bg)] border border-[var(--line)] rounded-xl px-2.5 py-2 whitespace-pre-line leading-snug max-h-[120px] overflow-y-auto">
                  {mobileEnLoading && "Translating..."}
                  {mobileEnFailed && "Translation unavailable right now."}
                  {mobileEnglishText}
                </div>
              )}

              {/* Auto-growing Draft Box with Tucked Voice + NL Pill */}
              <div className="relative rounded-2xl bg-[var(--bg)] border border-[var(--line)] focus-within:border-[var(--ink)] focus-within:bg-[var(--pane)] transition-colors">
                <textarea
                  ref={mobileExpandedTextareaRef}
                  rows={4}
                  value={content}
                  onFocus={() => handleFocusField("draft")}
                  onChange={(e) => editContent(e.target.value)}
                  placeholder="Edit Astra draft..."
                  className="w-full min-h-[100px] max-h-[220px] text-[15px] p-2.5 pr-18 bg-transparent text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none resize-none leading-snug"
                />
                <div className="absolute right-2 bottom-2 flex items-center gap-1">
                  {(caseId || key) && (
                    <button
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      disabled={isUploadingAttachment}
                      className="w-7 h-7 rounded-full flex items-center justify-center border bg-[var(--pane)] text-[var(--ink-2)] border-[var(--line)] hover:text-[var(--ink)] disabled:opacity-60 transition-colors cursor-pointer"
                      title="Attach file (also uploads to Google Drive)"
                      aria-label="Attach file"
                    >
                      {isUploadingAttachment ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin text-[#1a73e8]" />
                      ) : (
                        <Paperclip className="w-3.5 h-3.5" />
                      )}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => handleToggleVoice()}
                    className={cn(
                      "w-7 h-7 rounded-full flex items-center justify-center border transition-all cursor-pointer",
                      isListening
                        ? "bg-[#1a73e8] text-white border-[#1a73e8] animate-pulse"
                        : "bg-[var(--pane)] text-[var(--ink-2)] border-[var(--line)]"
                    )}
                    title={isListening ? "Stop dictation" : "Dictate draft edit"}
                  >
                    {isListening ? <MicOff className="w-3.5 h-3.5 text-white" /> : <Mic className="w-3.5 h-3.5 text-[var(--accent-ink)]" />}
                  </button>
                  <button
                    type="button"
                    onClick={() => setSpeechLang((prev) => (prev === "nl" ? "en" : "nl"))}
                    className={cn(
                      "px-1.5 h-7 rounded-full text-[10px] font-bold border inline-flex items-center gap-1 cursor-pointer",
                      speechLang === "nl"
                        ? "bg-amber-500/15 text-amber-700 border-amber-500/30"
                        : "bg-blue-500/15 text-blue-700 border-blue-500/30"
                    )}
                    title="Switch dictation language"
                  >
                    {speechLang === "nl" ? <FlagNL className="w-3 h-2" /> : <FlagUK className="w-3 h-2" />}
                    <span>{speechLang.toUpperCase()}</span>
                  </button>
                </div>
              </div>

              {renderAttachmentChips(c)}

              {activeChannel === "gmail" && (
                <SignatureControl
                  compact
                  enabled={signatureEnabled}
                  text={signatureText}
                  suggestedText={suggestedSignature}
                  onToggle={setSignatureEnabled}
                  onChangeText={setSignatureText}
                />
              )}

              <DraftCommitments commitments={activeCommitments} />
            </div>

            {/* Mobile Floating Enhance Prompt Bar (only open when Enhance button clicked) */}
            {renderEnhanceStatusBanner(c)}
            {isEnhanceOpen && renderEnhanceBar(c, true)}

            {/* Single Side-by-Side Bottom Action Row (pr-12 avoids overlap with floating Astra FAB) */}
            <div className="flex items-center gap-2 pr-12 sm:pr-0">
              <Button
                variant="primary"
                size="default"
                onClick={handleAccept}
                className="flex-1 h-10 rounded-full font-semibold text-xs sm:text-sm"
                icon={<AstraIcon className="w-4 h-4" />}
              >
                Accept &amp; send
              </Button>
            </div>
          </div>
  );
}
