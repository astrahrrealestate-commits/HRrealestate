"use client";

import React from "react";
import { Check, Forward, Reply, ReplyAll, Send, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import type { ComposerController } from "./useComposer";

/** Desktop draft card footer: Approve / Discard on the left, Reply / Reply all / Forward on the right. */
export function DesktopActionRow({ c }: { c: ComposerController }) {
  const {
    t,
    content,
    activeChannel,
    composeMode,
    switchComposeMode,
    canForward,
    replyAllCc,
    handleRejectClick,
    handleAccept,
    handleSendNormal,
    hasDraft,
  } = c;

  const isGmail = activeChannel === "gmail";
  const isForward = composeMode === "forward";

  const modeBtn = (active: boolean) =>
    cn(
      "inline-flex items-center gap-1.5 px-2 py-1 rounded-lg text-[12.5px] font-medium transition-colors cursor-pointer whitespace-nowrap",
      active
        ? "bg-[var(--selected)] text-[var(--ink)] font-semibold"
        : "text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)]/60"
    );

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
      {/* Left: Primary Approve / Send + Discard */}
      <div className="flex items-center gap-2.5 flex-wrap">
        {isForward ? (
          <button
            type="button"
            onClick={handleSendNormal}
            disabled={!content.trim()}
            className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-[#0F172A] hover:bg-[#1E293B] text-white text-[13px] font-semibold transition-colors cursor-pointer disabled:opacity-45 whitespace-nowrap"
          >
            <Forward className="w-3.5 h-3.5" />
            <span>Send forward</span>
          </button>
        ) : hasDraft ? (
          <button
            type="button"
            onClick={handleAccept}
            disabled={!content.trim()}
            className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-[#0F172A] hover:bg-[#1E293B] text-white text-[13px] font-semibold transition-colors cursor-pointer disabled:opacity-45 whitespace-nowrap"
          >
            <Check className="w-4 h-4 stroke-[2.4]" />
            <span>Approve</span>
          </button>
        ) : (
          <button
            type="button"
            onClick={handleSendNormal}
            disabled={!content.trim()}
            className="inline-flex items-center gap-1.5 h-9 px-4 rounded-lg bg-[#0F172A] hover:bg-[#1E293B] text-white text-[13px] font-semibold transition-colors cursor-pointer disabled:opacity-45 whitespace-nowrap"
          >
            <Send className="w-3.5 h-3.5" />
            <span>{t("Send")}</span>
          </button>
        )}

        {(hasDraft || isForward) && (
          <button
            type="button"
            onClick={handleRejectClick}
            className="inline-flex items-center gap-1.5 h-9 px-2.5 rounded-lg text-[13px] font-medium text-[var(--ink-2)] hover:text-red-600 hover:bg-red-50/60 transition-colors cursor-pointer whitespace-nowrap"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span>{isForward ? "Cancel" : "Discard"}</span>
          </button>
        )}
      </div>

      {/* Right: Reply / Reply all / Forward */}
      {isGmail && (
        <div className="flex items-center gap-1 flex-wrap ml-auto">
          <button
            type="button"
            aria-pressed={composeMode === "reply"}
            onClick={() => switchComposeMode("reply")}
            className={modeBtn(composeMode === "reply")}
          >
            <Reply className="w-3.5 h-3.5" />
            <span>Reply</span>
          </button>
          <button
            type="button"
            aria-pressed={composeMode === "reply_all"}
            onClick={() => switchComposeMode("reply_all")}
            title={
              replyAllCc.length > 0
                ? `Include ${replyAllCc.join(", ")} in Cc`
                : "Reply to all recipients (opens Cc)"
            }
            className={modeBtn(composeMode === "reply_all")}
          >
            <ReplyAll className="w-3.5 h-3.5" />
            <span>
              Reply all{replyAllCc.length > 0 ? ` (${replyAllCc.length})` : ""}
            </span>
          </button>
          {canForward && (
            <button
              type="button"
              aria-pressed={composeMode === "forward"}
              onClick={() => switchComposeMode("forward")}
              className={modeBtn(composeMode === "forward")}
            >
              <Forward className="w-3.5 h-3.5" />
              <span>Forward</span>
            </button>
          )}
        </div>
      )}
    </div>
  );
}
