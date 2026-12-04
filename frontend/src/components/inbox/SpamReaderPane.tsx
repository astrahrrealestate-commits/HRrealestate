"use client";

import React, { useState } from "react";
import { ArrowLeft, Code2, Inbox, ShieldAlert, Trash2 } from "lucide-react";
import { markNotSpam, trashSpamMessage, type SpamItem } from "@/lib/api";

interface SpamReaderPaneProps {
  item: SpamItem;
  canModify: boolean;
  onBack: () => void;
  onResolved: (id: string, toastMsg: string) => void;
}

export function SpamReaderPane({ item, canModify, onBack, onResolved }: SpamReaderPaneProps) {
  const [showHtml, setShowHtml] = useState(false);
  const [working, setWorking] = useState<"not-spam" | "trash" | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleNotSpam = async () => {
    if (!canModify || working) return;
    setWorking("not-spam");
    setErrorMsg(null);
    try {
      const res = await markNotSpam(item.id, item.mailbox);
      if (!res.ok) {
        setErrorMsg(res.error || "Could not move message to Inbox.");
        return;
      }
      onResolved(item.id, "Moved back to Inbox.");
    } finally {
      setWorking(null);
    }
  };

  const handleTrash = async () => {
    if (!canModify || working) return;
    setWorking("trash");
    setErrorMsg(null);
    try {
      const res = await trashSpamMessage(item.id, item.mailbox);
      if (!res.ok) {
        setErrorMsg(res.error || "Could not move message to Trash.");
        return;
      }
      onResolved(item.id, "Moved to Trash.");
    } finally {
      setWorking(null);
    }
  };

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="p-4 sm:px-6 border-b border-[var(--line)] bg-[var(--surface)] space-y-3 shrink-0">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={onBack}
              className="md:hidden inline-flex items-center gap-1 text-[12px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back
            </button>
            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-amber-50 text-amber-800 border border-amber-200">
              <ShieldAlert className="w-3 h-3" />
              Spam Quarantine
            </span>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {item.bodyHtml && (
              <button
                type="button"
                onClick={() => setShowHtml((prev) => !prev)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--line)] text-[12px] font-medium text-[var(--ink-2)] hover:bg-[var(--surface-2)] cursor-pointer"
              >
                <Code2 className="w-3.5 h-3.5" />
                <span>{showHtml ? "Show plain text" : "Show HTML"}</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => void handleNotSpam()}
              disabled={!canModify || working !== null}
              title={canModify ? "Move out of Spam into Inbox" : "Reconnect Google with modify permissions"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0A1B2F] hover:bg-[#102845] text-white text-[12px] font-semibold cursor-pointer disabled:opacity-50"
            >
              <Inbox className="w-3.5 h-3.5" />
              <span>{working === "not-spam" ? "Moving..." : "Not spam"}</span>
            </button>
            <button
              type="button"
              onClick={() => void handleTrash()}
              disabled={!canModify || working !== null}
              title={canModify ? "Move message to Gmail Trash" : "Reconnect Google with modify permissions"}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-rose-200 bg-rose-50 hover:bg-rose-100 text-rose-700 text-[12px] font-semibold cursor-pointer disabled:opacity-50"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>{working === "trash" ? "Moving..." : "Move to Trash"}</span>
            </button>
          </div>
        </div>

        <h2 className="text-[16px] font-semibold text-[var(--ink)] truncate">
          {item.subject || "(No subject)"}
        </h2>

        <div className="text-[12px] text-[var(--ink-2)] space-y-0.5">
          <div>
            <span className="font-semibold text-[var(--ink)]">From:</span>{" "}
            {item.fromName ? `${item.fromName} <${item.fromAddr}>` : item.fromAddr}
          </div>
          {item.to.length > 0 && (
            <div>
              <span className="font-semibold text-[var(--ink)]">To:</span> {item.to.join(", ")}
            </div>
          )}
        </div>

        {errorMsg && (
          <div className="px-3 py-2 rounded-lg bg-rose-50 border border-rose-200 text-[12px] text-rose-700 font-medium">
            {errorMsg}
          </div>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-3">
        <div className="rounded-lg border border-amber-200 dark:border-amber-800/50 bg-amber-50/70 dark:bg-amber-950/30 px-3.5 py-2.5 text-[12px] text-amber-900 dark:text-amber-200">
          Spam messages are isolated from Inbox threads, search, and AI processing. Plain text is shown by
          default for safety.
        </div>

        <div className="rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5">
          {showHtml && item.bodyHtml ? (
            <div
              className="prose prose-sm max-w-none text-[var(--ink)]"
              dangerouslySetInnerHTML={{ __html: item.bodyHtml }}
            />
          ) : (
            <pre className="whitespace-pre-wrap font-sans text-[13.5px] leading-relaxed text-[var(--ink)]">
              {item.body || "(No readable text content)"}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}
