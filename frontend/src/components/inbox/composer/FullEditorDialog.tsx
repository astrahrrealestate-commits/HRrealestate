"use client";

import React from "react";
import { X, Mic, MicOff } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { cn } from "@/lib/utils";
import { ComposerRecipientHeader } from "./RecipientHeader";
import { SignatureControl } from "./SignatureControl";
import type { ComposerController } from "./useComposer";

/** Full-height editor (mobile sheet, desktop dialog) for long replies. */
export function FullEditorDialog({ c }: { c: ComposerController }) {
  const { subject, activeChannel, setIsEditingFull, fullEditText, setFullEditText, handleFocusField, isListening, stopListening, handleToggleVoice, handleSaveFullEdit, hasDraft, signatureEnabled, setSignatureEnabled, signatureText, setSignatureText, suggestedSignature } = c;
  return (
        <div
          className="fixed inset-0 z-50 bg-[var(--pane)] sm:bg-black/40 sm:backdrop-blur-[1px] flex flex-col sm:items-center sm:justify-center sm:p-6"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              stopListening();
              setIsEditingFull(false);
            }
          }}
        >
          <div className="flex-1 sm:flex-initial flex flex-col w-full h-full sm:max-w-3xl sm:h-[78vh] sm:max-h-[760px] bg-[var(--pane)] sm:rounded-[14px] sm:border sm:border-[var(--line)] sm:shadow-2xl overflow-hidden">
            <div className="h-14 px-4 sm:px-5 border-b border-[var(--line)] flex items-center justify-between gap-3 flex-shrink-0 bg-[var(--bg)]/50">
              <div className="min-w-0 flex items-center gap-2.5">
                <span className="font-heading font-bold text-[15px] sm:text-[16px] text-[var(--ink)] shrink-0">
                  {hasDraft ? "Edit AI Draft" : "Compose Reply"}
                </span>
                {subject && (
                  <span className="hidden sm:inline text-xs text-[var(--ink-3)] truncate">
                    · {subject}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => handleToggleVoice(fullEditText)}
                  className={cn(
                    "p-1.5 rounded-full transition-all cursor-pointer flex items-center justify-center shrink-0 border",
                    isListening
                      ? "bg-[#1a73e8] text-white border-[#1a73e8] shadow-[0_0_12px_rgba(26,115,232,0.6)] animate-pulse"
                      : "bg-[var(--pane)] text-[var(--ink-2)] border-[var(--line)]"
                  )}
                  title={isListening ? "Listening... click to stop" : "Voice dictation"}
                >
                  {isListening ? <MicOff className="w-4 h-4 stroke-[2.5] text-white" /> : <Mic className="w-4 h-4 stroke-[2]" />}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    stopListening();
                    setIsEditingFull(false);
                  }}
                  className="p-1.5 rounded-lg text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer"
                  title="Close expanded editor"
                  aria-label="Close expanded editor"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            <ComposerRecipientHeader c={c} className="px-4 sm:px-5 border-b border-[var(--line)]" />

            <div className="flex-1 p-4 sm:p-5 flex flex-col gap-3 min-h-0">
              <textarea
                autoFocus
                value={fullEditText}
                onFocus={() => handleFocusField("draft")}
                onChange={(e) => setFullEditText(e.target.value)}
                className="flex-1 w-full text-base sm:text-[14.5px] leading-relaxed p-3.5 bg-[var(--bg)] border border-[var(--line)] rounded-[var(--radius-ctl)] text-[var(--ink)] focus:outline-none focus:border-[var(--ink)] resize-none overflow-y-auto"
              />
              {activeChannel === "gmail" && (
                <SignatureControl
                  enabled={signatureEnabled}
                  text={signatureText}
                  suggestedText={suggestedSignature}
                  onToggle={setSignatureEnabled}
                  onChangeText={setSignatureText}
                />
              )}
            </div>

            <div className="p-4 sm:px-5 border-t border-[var(--line)] flex gap-2 sm:justify-end pb-[max(1rem,env(safe-area-inset-bottom))]">
              <Button
                variant="ghost"
                size="default"
                className="flex-1 sm:flex-initial sm:px-5"
                onClick={() => {
                  stopListening();
                  setIsEditingFull(false);
                }}
              >
                Cancel
              </Button>
              <Button
                variant="primary"
                size="default"
                className="flex-1 sm:flex-initial sm:px-6 font-bold"
                onClick={handleSaveFullEdit}
              >
                Save Draft
              </Button>
            </div>
          </div>
        </div>
  );
}
