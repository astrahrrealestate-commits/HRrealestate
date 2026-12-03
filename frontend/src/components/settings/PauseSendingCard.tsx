"use client";

import React, { useEffect, useState } from "react";
import { Button } from "@/components/ui/Button";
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

  const state = paused === null ? "State unknown" : paused ? "Sending is paused" : "Sending is on";

  return (
    <div className="border border-[var(--line)] rounded-[var(--radius-pane)] bg-[var(--pane)] p-5 flex items-center justify-between gap-4">
      <div className="min-w-0">
        <span className="text-sm font-semibold text-[var(--ink)] block">{state}</span>
        <p className="text-xs text-[var(--ink-3)] mt-0.5 leading-relaxed">
          Pausing stops every outbound message for the company. Resuming sends what you had already approved.
        </p>
        {problem && <p className="text-xs text-red-600 mt-1">{problem}</p>}
      </div>
      <div className="shrink-0 flex gap-2">
        <Button onClick={() => void change(true)} disabled={busy || paused === true}>
          Pause sending
        </Button>
        <Button onClick={() => void change(false)} disabled={busy || paused === false}>
          Resume
        </Button>
      </div>
    </div>
  );
}
