"use client";

import React from "react";
import { Send, Loader2, Mic, MicOff, Languages, Sparkles, Paperclip } from "lucide-react";
import { AstraIcon } from "@/components/ui/AstraBrand";
import { FlagUK, FlagNL } from "@/components/ui/FlagIcons";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/utils";
import type { ComposerController } from "./useComposer";

/** Desktop reply box footer: utilities on the left, Reject / Accept & send or Send on the right. */
export function DesktopActionRow({ c }: { c: ComposerController }) {
  const { t, key, caseId, content, isEnhanceOpen, setIsEnhanceOpen, enhanceTextareaRef, activeVoiceField, handleFocusField, isListening, voiceError, speechLang, setSpeechLang, handleToggleVoice, isTranslating, lastTranslation, setLastTranslation, translateNotice, editContent, translateContentToDutch, handleRejectClick, handleAccept, handleSendNormal, hasDraft, fileInputRef, isUploadingAttachment } = c;
  return (
          <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
            {/* Left utilities: Enhance toggle + Dictate + Lang + Translate to Dutch + Attach */}
            <div className="flex items-center gap-1 flex-wrap">
              <button
                type="button"
                onClick={() => {
                  setIsEnhanceOpen((prev) => {
                    const next = !prev;
                    handleFocusField(next ? "prompt" : "draft");
                    return next;
                  });
                  setTimeout(() => enhanceTextareaRef.current?.focus(), 40);
                }}
                className={cn(
                  "px-2.5 py-1 rounded-lg text-xs font-semibold transition-colors cursor-pointer flex items-center gap-1.5 shrink-0 select-none",
                  isEnhanceOpen
                    ? "bg-[#1a73e8]/12 text-[#1a73e8]"
                    : "text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/70"
                )}
                title="Open AI draft enhancement prompt"
              >
                <Sparkles className="w-3.5 h-3.5 text-[#1a73e8]" />
                <span>{hasDraft ? "Enhance" : "Create AI Draft"}</span>
              </button>

              <button
                type="button"
                onClick={() => handleToggleVoice()}
                className={cn(
                  "px-2 py-1 rounded-lg text-xs font-medium transition-colors cursor-pointer flex items-center gap-1.5 shrink-0 select-none",
                  isListening
                    ? "bg-[#1a73e8] text-white shadow-[0_0_12px_rgba(26,115,232,0.5)] animate-pulse font-semibold"
                    : "text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/70"
                )}
                title={
                  isListening
                    ? "Listening... click to stop"
                    : `Dictate into ${activeVoiceField === "prompt" && isEnhanceOpen ? "AI prompt" : "draft"} (${speechLang === "nl" ? "Dutch" : "English"})`
                }
                aria-label="Voice input"
              >
                {isListening ? (
                  <MicOff className="w-3.5 h-3.5 text-white stroke-[2.5]" />
                ) : (
                  <Mic className="w-3.5 h-3.5 text-[var(--accent-ink)] stroke-[2]" />
                )}
                <span>
                  {isListening
                    ? activeVoiceField === "prompt"
                      ? "Listening (Prompt)..."
                      : "Listening..."
                    : activeVoiceField === "prompt" && isEnhanceOpen
                      ? "Dictate Prompt"
                      : "Dictate"}
                </span>
              </button>

              <button
                type="button"
                onClick={() => setSpeechLang((prev) => (prev === "nl" ? "en" : "nl"))}
                className="text-[11px] font-bold px-2 py-1 rounded-lg transition-colors cursor-pointer flex items-center gap-1 select-none text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/70"
                title={speechLang === "nl" ? "Voice language: Nederlands (click to switch to English)" : "Voice language: English (click to switch to Nederlands)"}
              >
                <span className="inline-flex items-center gap-1">
                  {speechLang === "nl" ? <FlagNL className="w-3.5 h-2.5" /> : <FlagUK className="w-3.5 h-2.5" />}
                  <span>{speechLang === "nl" ? "NL" : "EN"}</span>
                </span>
              </button>

              {isListening && (
                <span className="text-[11.5px] text-cyan-600 dark:text-cyan-400 font-medium animate-pulse flex items-center gap-1.5 pl-1">
                  <span className="w-1.5 h-1.5 rounded-full bg-cyan-500 animate-ping inline-block" />
                  <span>
                    {speechLang === "nl"
                      ? "Luisteren (NL)..."
                      : "Listening (EN)..."}
                  </span>
                </span>
              )}

              {voiceError && !isListening && (
                <span className="text-[11.5px] text-amber-600 dark:text-amber-400 font-medium pl-1">{voiceError}</span>
              )}

              {content.trim() && (
                <button
                  type="button"
                  onClick={() => void translateContentToDutch()}
                  disabled={isTranslating}
                  className="text-[11px] font-semibold px-2 py-1 rounded-lg transition-colors cursor-pointer flex items-center gap-1 select-none text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/70 disabled:opacity-60"
                  title="Translate the text in the box to Dutch before sending"
                >
                  {isTranslating ? <Loader2 className="w-3 h-3 animate-spin" /> : <Languages className="w-3 h-3" />}
                  <span>{isTranslating ? "Vertalen…" : "Translate to Dutch"}</span>
                </button>
              )}
              {translateNotice && !isTranslating && (
                <span className="text-[11.5px] text-amber-600 dark:text-amber-400 font-medium pl-1">{translateNotice}</span>
              )}
              {lastTranslation && content === lastTranslation.to && (
                <button
                  type="button"
                  onClick={() => {
                    editContent(lastTranslation.from);
                    setLastTranslation(null);
                  }}
                  className="text-xs text-[var(--ink-3)] underline hover:text-[var(--ink)] cursor-pointer"
                >
                  Undo translation
                </button>
              )}
              {(caseId || key) && (
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isUploadingAttachment}
                  className="text-[11px] font-semibold px-2 py-1 rounded-lg transition-colors cursor-pointer flex items-center gap-1 select-none text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/70 disabled:opacity-60"
                  title="Attach file for Gmail/WhatsApp & sync to Google Drive"
                >
                  {isUploadingAttachment ? (
                    <Loader2 className="w-3 h-3 animate-spin text-[#1a73e8]" />
                  ) : (
                    <Paperclip className="w-3 h-3" />
                  )}
                  <span>{isUploadingAttachment ? "Uploading…" : "Attach"}</span>
                </button>
              )}
            </div>

            {/* Right floating actions */}

              {/* Right actions (no redundant Edit button while already editing inline) */}
              {hasDraft ? (
                <div className="flex flex-wrap items-center gap-1.5 justify-end ml-auto">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={handleRejectClick}
                    className="text-[var(--ink-3)] hover:text-red-600 whitespace-nowrap shrink-0 h-8 px-2.5"
                  >
                    {t("Reject")}
                  </Button>
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={handleAccept}
                    className="whitespace-nowrap shrink-0 px-3.5 h-8 font-bold"
                    icon={<AstraIcon className="w-3.5 h-3.5" />}
                  >
                    {t("inbox.approve_draft", "Accept & send")}
                  </Button>
                </div>
              ) : (
                <div className="flex flex-wrap items-center gap-1.5 justify-end ml-auto">
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={handleSendNormal}
                    disabled={!content.trim()}
                    icon={<Send className="w-3.5 h-3.5 fill-current" />}
                    className="px-4 h-8 font-bold"
                  >
                    {t("Send")}
                  </Button>
                </div>
              )}
            </div>
  );
}
