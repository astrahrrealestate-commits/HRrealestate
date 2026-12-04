"use client";

import React, { useState } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";

interface MessageRecipientsProps {
  from?: string;
  to?: string[];
  cc?: string[];
  date?: string;
  /** Shown only where it changes (or on the first message), like Gmail. */
  subject?: string;
  /** Start opened (tests and print). */
  defaultOpen?: boolean;
}

const nameOf = (address: string) => {
  const m = address.match(/^\s*"?([^"<]+?)"?\s*<[^>]+>\s*$/);
  return (m ? m[1] : address).trim();
};

/** Gmail's "to Anna, +2 ▾" line under a sender; opens into From / To / Cc / Date / Subject. */
export function MessageRecipients({ from, to = [], cc = [], date, subject, defaultOpen = false }: MessageRecipientsProps) {
  const [open, setOpen] = useState(defaultOpen);
  const everyone = [...to, ...cc];
  if (everyone.length === 0 && !subject) return null;

  const first = everyone[0] ? nameOf(everyone[0]) : "";
  const more = everyone.length - 1;
  const rows: Array<[string, string]> = [
    ...(from ? [["From", from] as [string, string]] : []),
    ...(to.length ? [["To", to.join(", ")] as [string, string]] : []),
    ...(cc.length ? [["Cc", cc.join(", ")] as [string, string]] : []),
    ...(date ? [["Date", date] as [string, string]] : []),
    ...(subject ? [["Subject", subject] as [string, string]] : []),
  ];

  return (
    <div className="text-[11.5px] text-[var(--ink-3)] min-w-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="inline-flex items-center gap-0.5 max-w-full rounded hover:text-[var(--ink)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
        title={open ? "Hide details" : "Show details"}
      >
        <span className="truncate">
          {first ? `to ${first}` : "details"}
          {more > 0 && <span className="tabular-nums">, +{more}</span>}
        </span>
        {open ? <ChevronUp className="w-3 h-3 shrink-0" /> : <ChevronDown className="w-3 h-3 shrink-0" />}
      </button>
      {open && (
        <dl className="mt-1.5 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 rounded-md border border-[var(--line)] bg-[var(--pane)] px-2.5 py-2">
          {rows.map(([label, value]) => (
            <React.Fragment key={label}>
              <dt className="text-right text-[var(--ink-3)]">{label}:</dt>
              <dd className="text-[var(--ink-2)] break-words">{value}</dd>
            </React.Fragment>
          ))}
        </dl>
      )}
    </div>
  );
}
