"use client";

import React, { useEffect, useState } from "react";
import { PauseCircle, PlayCircle, SendHorizontal } from "lucide-react";
import { cn } from "@/lib/utils";
import { getSendingPaused, setSendingPaused } from "@/lib/companyPause";

export function PauseSendingCard() {
  const [paused, setPaused] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    void getSendingPaused().then(setPaused);
  }, []);

  const change = async (next: boolean) => {
    setBusy(true);
    const result = await setSendingPaused(next);
    if (result.ok) setPaused(result.paused);
    setProblem(result.ok ? "" : result.error);
    setBusy(false);
  };

  const stateLabel =
    paused === null
      ? "Checking outbound status..."
      : paused
        ? "Outbound sending is paused"
        : "Outbound sending is active";

  return (
    <div className="border border-[var(--line)] rounded-xl bg-[var(--pane)] p-5 sm:p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div className="flex items-start gap-3.5 min-w-0">
        <div
          className={cn(
            "w-9 h-9 rounded-lg border flex items-center justify-center shrink-0 mt-0.5",
            paused
              ? "bg-amber-500/10 border-amber-500/30 text-amber-500"
              : "bg-emerald-500/10 border-emerald-500/25 text-emerald-500"
          )}
        >
          <SendHorizontal className="w-4 h-4" />
        </div>
        <div className="min-w-0">
          <span className="text-sm font-semibold text-[var(--ink)] block">
            {stateLabel}
          </span>
          <p className="text-xs text-[var(--ink-3)] mt-0.5 leading-relaxed">
            Pausing holds all outgoing emails and WhatsApp messages across the company until resumed.
          </p>
          {problem && <p className="text-xs text-rose-500 mt-1">{problem}</p>}
        </div>
      </div>

      <div className="shrink-0 flex items-center gap-2 self-start sm:self-center">
        <button
          type="button"
          onClick={() => void change(true)}
          disabled={busy || paused === true}
          className={cn(
            "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed",
            paused === true
              ? "bg-amber-500/15 border-amber-500/30 text-amber-600 dark:text-amber-300"
              : "border-[var(--line)] bg-[var(--bg)] text-[var(--ink)] hover:bg-[var(--selected)]"
          )}
        >
          <PauseCircle className="w-3.5 h-3.5" />
          <span>Pause</span>
        </button>
        <button
          type="button"
          onClick={() => void change(false)}
          disabled={busy || paused === false}
          className={cn(
            "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-opacity cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed",
            "bg-[var(--ink)] text-[var(--pane)] hover:opacity-90"
          )}
        >
          <PlayCircle className="w-3.5 h-3.5" />
          <span>Resume</span>
        </button>
      </div>
    </div>
  );
}
