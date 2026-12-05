"use client";

import React from "react";
import { AstraIcon } from "@/components/ui/AstraBrand";
import { Button } from "@/components/ui/Button";
import { DraftCommitments } from "@/components/inbox/DraftCommitments";
import { cn } from "@/lib/utils";
import type { ComposerController } from "./useComposer";

/** Desktop, collapsed: one line with the draft preview, Edit / Reply and Accept & send. */
export function DesktopCollapsedBar({ c }: { c: ComposerController }) {
  const { t, className, drafts, content, openDesktopReply, handleAccept, hasDraft, activeCommitments } = c;
  return (
        <div
          className={cn(
            "hidden sm:flex shrink-0 px-4 sm:px-6 pt-1 pb-[max(1.5rem,env(safe-area-inset-bottom))] bg-transparent select-none",
            className
          )}
        >
          <div
            className={cn(
              "w-full max-w-[760px] mx-auto flex flex-col overflow-hidden rounded-[16px] border transition-all",
              hasDraft
                ? "border-[#93C5FD] bg-gradient-to-r from-[#EFF6FF] via-[var(--pane)] to-[var(--pane)] shadow-[0_12px_34px_rgba(26,115,232,0.18)] ring-1 ring-[#1a73e8]/15"
                : "border-[var(--line)] bg-[var(--pane)] shadow-[0_10px_28px_rgba(10,27,47,0.11)] hover:shadow-[0_12px_32px_rgba(10,27,47,0.14)]"
            )}
          >
            <DraftCommitments commitments={activeCommitments} />
            <div className="w-full flex items-center justify-between gap-3 px-4 py-3">
              <button
                type="button"
                onClick={openDesktopReply}
                className="flex-1 flex items-center gap-2.5 min-w-0 text-left px-1.5 py-1 rounded-[10px] hover:bg-black/[0.03] transition-colors cursor-pointer"
              >
                {hasDraft && (
                  <span className="w-7 h-7 rounded-full bg-[#1a73e8]/12 text-[#1a73e8] inline-flex items-center justify-center shrink-0">
                    <AstraIcon className="w-4 h-4" />
                  </span>
                )}
                <span className="truncate text-[13.5px] text-[var(--ink-2)]">
                  {hasDraft ? (
                    <>
                      <strong className="font-semibold text-[#0A1B2F]">AI Draft ready ({drafts.length}):</strong>{" "}
                      <span>&ldquo;{(content || drafts[0]?.text || "").replace(/\s+/g, " ").slice(0, 110)}...&rdquo;</span>
                    </>
                  ) : (
                    t("inbox.reply_placeholder", "Click to reply...")
                  )}
                </span>
              </button>

              <div className="flex items-center gap-2 shrink-0">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={openDesktopReply}
                  className="h-9 px-3 text-[12.5px] border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] rounded-[10px]"
                >
                  {hasDraft ? t("Edit") : "Reply"}
                </Button>
                {hasDraft && (
                  <Button
                    variant="primary"
                    size="sm"
                    onClick={handleAccept}
                    className="h-9 px-3.5 text-[12.5px] font-bold rounded-[10px] shadow-xs"
                    icon={<AstraIcon className="w-3.5 h-3.5" />}
                  >
                    {t("inbox.approve_draft", "Accept & send")}
                  </Button>
                )}
              </div>
            </div>
          </div>
        </div>
  );
}
