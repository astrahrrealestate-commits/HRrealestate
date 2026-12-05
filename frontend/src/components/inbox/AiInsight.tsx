"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronUp, AlertTriangle } from "lucide-react";
import { AstraIcon } from "@/components/ui/AstraBrand";
import { cn } from "@/lib/utils";

export interface InsightFact {
  label: string;
  value: string;
  isAlert?: boolean;
}

export interface AiInsightData {
  ticketNumber?: string;
  urgency?: string;
  contractorName?: string;
  arrivalTime?: string;
  summary?: string;
  facts?: InsightFact[];
  whatWillHappen?: string[];
}

interface AiInsightProps {
  data?: AiInsightData;
  className?: string;
  defaultExpanded?: boolean;
}

/**
 * Structured top-of-email Astra briefing card:
 * - Soft tinted card placed above the email messages.
 * - Expanded by default with a collapsible header toggle.
 * - Shows a short summary brief followed by a responsive 3-column metadata grid.
 */
export function AiInsight({ data, className, defaultExpanded = true }: AiInsightProps) {
  const [isExpanded, setIsExpanded] = useState(defaultExpanded);

  if (!data) return null;

  const hasRealTicket = data.ticketNumber && !data.ticketNumber.startsWith("#");
  const defaultFacts: InsightFact[] =
    data.facts ||
    [
      hasRealTicket && { label: "Ticket", value: data.ticketNumber },
      data.urgency && { label: "Priority", value: data.urgency.toUpperCase(), isAlert: true },
      data.contractorName && { label: "Contractor", value: data.contractorName },
      data.arrivalTime && { label: "Arrival window", value: data.arrivalTime },
    ].filter((f): f is InsightFact => Boolean(f));

  const defaultSteps: string[] = data.whatWillHappen || [];
  const summaryText = data.summary?.trim();
  const collapsedPreview =
    summaryText ||
    [data.urgency, data.contractorName, data.arrivalTime].filter(Boolean).join(" · ");

  if (!summaryText && defaultFacts.length === 0 && defaultSteps.length === 0) {
    return null;
  }

  return (
    <div
      className={cn(
        "rounded-xl border border-[#DCE6F2] dark:border-[var(--line)] bg-[#F3F7FC] dark:bg-[var(--selected)]/40 transition-colors",
        className
      )}
    >
      {/* Briefing Header + Collapse Toggle */}
      <button
        type="button"
        onClick={() => setIsExpanded((prev) => !prev)}
        aria-expanded={isExpanded}
        className={cn(
          "w-full px-4 py-2.5 flex items-center justify-between gap-3 text-left hover:bg-[#EAF1FA]/70 dark:hover:bg-[var(--selected)]/60 transition-colors cursor-pointer",
          isExpanded ? "rounded-t-xl" : "rounded-xl"
        )}
      >
        <div className="flex items-center gap-2 min-w-0 flex-1">
          <AstraIcon className="w-3.5 h-3.5 text-[#1a73e8] shrink-0" />
          <span className="text-[12.5px] font-semibold text-[var(--ink-2)] shrink-0">
            Astra briefing
          </span>
          {!isExpanded && collapsedPreview && (
            <span className="text-[12.5px] text-[var(--ink-3)] truncate">
              · {collapsedPreview}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 text-[11px] text-[var(--ink-3)] font-medium shrink-0">
          {!isExpanded && defaultFacts.length > 0 && (
            <span className="hidden sm:inline">{defaultFacts.length} details</span>
          )}
          {isExpanded ? (
            <ChevronUp className="w-3.5 h-3.5" />
          ) : (
            <ChevronDown className="w-3.5 h-3.5" />
          )}
        </div>
      </button>

      {/* Expanded Briefing Content */}
      {isExpanded && (
        <div className="px-4 pb-3.5 pt-0.5 space-y-3">
          {summaryText && (
            <p className="text-[13.5px] leading-[1.55] font-medium text-[var(--ink)] break-words">
              {summaryText}
            </p>
          )}

          {defaultFacts.length > 0 && (
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-x-6 gap-y-2.5 pt-0.5">
              {defaultFacts.map((fact, idx) => (
                <div key={`${fact.label}-${idx}`} className="min-w-0">
                  <div className="text-[11px] text-[var(--ink-3)] leading-tight">
                    {fact.label}
                  </div>
                  <div
                    className={cn(
                      "mt-0.5 text-[12.5px] font-medium text-[var(--ink)] leading-snug break-words flex items-start gap-1",
                      fact.isAlert && "text-[var(--accent-ink)] font-semibold"
                    )}
                  >
                    {fact.isAlert && (
                      <AlertTriangle className="w-3.5 h-3.5 text-[var(--accent-ink)] shrink-0 mt-0.5" />
                    )}
                    <span>{fact.value}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          {defaultSteps.length > 0 && (
            <div className="pt-2 border-t border-[#DCE6F2] dark:border-[var(--line)]">
              <span className="text-[11px] font-semibold text-[var(--ink-3)] uppercase tracking-wider block mb-1.5">
                What will happen on approval
              </span>
              <ol className="space-y-1 text-[12.5px] text-[var(--ink-2)]">
                {defaultSteps.map((step, idx) => (
                  <li key={idx} className="flex items-start gap-2">
                    <span className="font-mono text-[11px] text-[var(--ink-3)] w-4 shrink-0 pt-0.5">
                      {idx + 1}.
                    </span>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
