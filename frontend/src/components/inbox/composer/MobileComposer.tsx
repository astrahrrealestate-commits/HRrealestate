"use client";

import React from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import { MobileChatBar } from "./MobileChatBar";
import { MobileDraftSheet } from "./MobileDraftSheet";
import { ComposerRecipientHeader } from "./RecipientHeader";
import type { ComposerController } from "./useComposer";

/** Mobile composer (below sm): quoted message, voice status, then the chat bar or the expanded draft sheet. */
export function MobileComposer({ c }: { c: ComposerController }) {
  const { className, replyingTo, onClearReplyingTo, isListening, speechLang, stopListening, isMobileDraftsOpen } = c;
  return (
      <div
        className={cn(
          "sm:hidden shrink-0 border-t border-[var(--line)] bg-[var(--pane)] px-3 pt-2.5 pb-2.5 flex flex-col gap-2 select-none",
          className
        )}
      >
        {/* Quoted Message Preview */}
        <ComposerRecipientHeader c={c} className="-mt-1 border-b border-[var(--line)]/70" />

        {replyingTo && (
          <div className="flex items-start justify-between gap-2 p-2 px-2.5 rounded-[10px] bg-[var(--selected)] border-l-2 border-l-[var(--accent)] border border-[var(--line)] text-xs">
            <div className="min-w-0">
              <span className="font-semibold text-[var(--ink)] block truncate text-[11px]">
                Replying to {replyingTo.sender}:
              </span>
              <p className="text-[var(--ink-2)] truncate line-clamp-1 italic text-[11px]">
                &ldquo;{replyingTo.text}&rdquo;
              </p>
            </div>
            {onClearReplyingTo && (
              <button
                type="button"
                onClick={onClearReplyingTo}
                className="p-1 rounded text-[var(--ink-3)] hover:text-[var(--ink)] shrink-0 cursor-pointer"
                title="Cancel quote"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        )}

        {/* Live Voice Status Indicator */}
        {isListening && (
          <div className="flex items-center justify-between px-3 py-1 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-[11px] text-cyan-700 dark:text-cyan-300 font-medium">
            <span className="flex items-center gap-1.5">
              <span className="w-1.5 h-1.5 rounded-full bg-cyan-500 animate-ping inline-block" />
              <span>
                {speechLang === "nl"
                  ? "Luisteren naar spraak (Nederlands)..."
                  : "Listening to speech (English)..."}
              </span>
            </span>
            <button
              type="button"
              onClick={stopListening}
              className="text-[10.5px] font-bold underline cursor-pointer ml-2"
            >
              Stop
            </button>
          </div>
        )}

        {/* COLLAPSED STATE (Option 2): Centered Floating Draft Switcher Pill + Pre-filled Pill Chat Bar */}
        {!isMobileDraftsOpen ? <MobileChatBar c={c} /> : <MobileDraftSheet c={c} />}
      </div>
  );
}
