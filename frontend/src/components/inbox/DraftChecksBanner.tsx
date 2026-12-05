"use client";

import React, { useState } from "react";
import { AlertTriangle, Check, ChevronDown, ChevronUp } from "lucide-react";
import type { DraftCheck } from "@/types/dashboard";
import { cn } from "@/lib/utils";

interface DraftChecksBannerProps {
  checks?: readonly DraftCheck[];
  commitments?: readonly string[];
  sources?: readonly string[];
}

/**
 * Expandable green status banner ("5 checks passed") inside the draft card.
 * Shows individual safety checks, commitments, and sources when expanded.
 */
export function DraftChecksBanner({
  checks = [],
  commitments = [],
  sources = [],
}: DraftChecksBannerProps) {
  const [isOpen, setIsOpen] = useState(false);

  const cleanCommitments = commitments.map((c) => c.trim()).filter(Boolean);
  const cleanSources = sources.map((s) => s.trim()).filter(Boolean);
  if (checks.length === 0 && cleanCommitments.length === 0) return null;

  const passedCount = checks.filter((c) => c.passed).length;
  const allPassed = checks.length > 0 && passedCount === checks.length;
  const headline =
    checks.length > 0
      ? allPassed
        ? `${checks.length} checks passed`
        : `${passedCount}/${checks.length} checks passed`
      : `${cleanCommitments.length} commitment${cleanCommitments.length === 1 ? "" : "s"} to review`;

  return (
    <div
      data-testid="draft-checks-banner"
      className={cn(
        "rounded-xl border text-[12.5px] transition-colors overflow-hidden",
        allPassed || checks.length === 0
          ? "border-[#BBF7D0] bg-[#ECFDF5] text-[#15803D]"
          : "border-amber-200 bg-amber-50 text-amber-900"
      )}
    >
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        className="w-full px-3.5 py-2 flex items-center justify-between gap-2 text-left font-semibold cursor-pointer hover:bg-black/[0.02] transition-colors"
      >
        <span className="inline-flex items-center gap-2 min-w-0">
          {allPassed || checks.length === 0 ? (
            <Check className="w-4 h-4 shrink-0 stroke-[2.4]" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0 text-amber-600" />
          )}
          <span className="truncate">{headline}</span>
        </span>
        {isOpen ? (
          <ChevronUp className="w-4 h-4 shrink-0 opacity-75" />
        ) : (
          <ChevronDown className="w-4 h-4 shrink-0 opacity-75" />
        )}
      </button>

      {isOpen && (
        <div className="px-3.5 pb-3 pt-1 border-t border-black/5 space-y-2.5 text-[12px] text-[var(--ink-2)] bg-white/60">
          {checks.length > 0 && (
            <ul className="space-y-1.5">
              {checks.map((chk) => (
                <li key={chk.id} className="flex items-start gap-2">
                  {chk.passed ? (
                    <Check className="w-3.5 h-3.5 text-emerald-600 shrink-0 mt-0.5 stroke-[2.4]" />
                  ) : (
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-600 shrink-0 mt-0.5" />
                  )}
                  <div className="min-w-0">
                    <span className="font-medium text-[var(--ink)]">{chk.label}</span>
                    {chk.detail && (
                      <span className="text-[var(--ink-3)] block text-[11px]">{chk.detail}</span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}

          {cleanCommitments.length > 0 && (
            <div className="pt-1.5 border-t border-black/5">
              <span className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">
                Commitments in this reply
              </span>
              <ul className="list-disc pl-4 space-y-0.5 text-[var(--ink)]">
                {cleanCommitments.map((item, idx) => (
                  <li key={`${idx}-${item}`}>{item}</li>
                ))}
              </ul>
            </div>
          )}

          {cleanSources.length > 0 && (
            <div className="pt-1.5 border-t border-black/5">
              <span className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">
                Sources checked
              </span>
              <div className="flex flex-wrap gap-1.5">
                {cleanSources.map((src, idx) => (
                  <span
                    key={`${idx}-${src}`}
                    className="px-2 py-0.5 rounded-md bg-[var(--bg)] border border-[var(--line)] text-[11px] text-[var(--ink-2)]"
                  >
                    {src}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
