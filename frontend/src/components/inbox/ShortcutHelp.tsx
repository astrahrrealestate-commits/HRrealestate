"use client";

import React from "react";
import { Keyboard, X } from "lucide-react";
import { SEARCH_HELP, SHORTCUT_HELP } from "@/lib/inboxSearch";

/** The "?" sheet: inbox keyboard shortcuts and search operators. */
export function ShortcutHelp({ onClose }: { onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Keyboard shortcuts"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-[560px] max-h-[85vh] overflow-y-auto rounded-[12px] border border-[var(--line)] bg-[var(--pane)] shadow-xl"
      >
        <div className="flex items-center justify-between px-4 h-11 border-b border-[var(--line)]">
          <span className="inline-flex items-center gap-2 text-[14px] font-semibold text-[var(--ink)]">
            <Keyboard className="w-4 h-4" /> Keyboard shortcuts
          </span>
          <button
            type="button"
            onClick={onClose}
            autoFocus
            aria-label="Close"
            className="w-8 h-8 inline-flex items-center justify-center rounded-md text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <Section title="Shortcuts" rows={SHORTCUT_HELP} />
        <Section title="Search operators" rows={SEARCH_HELP} />
      </div>
    </div>
  );
}

function Section({ title, rows }: { title: string; rows: Array<[string, string]> }) {
  return (
    <section className="px-4 py-3">
      <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2">{title}</h3>
      <dl className="grid grid-cols-[minmax(120px,auto)_1fr] gap-x-4 gap-y-1.5 text-[12.5px]">
        {rows.map(([keys, what]) => (
          <React.Fragment key={keys}>
            <dt>
              <kbd className="font-mono text-[11.5px] px-1.5 py-0.5 rounded border border-[var(--line)] bg-[var(--bg)] text-[var(--ink)]">
                {keys}
              </kbd>
            </dt>
            <dd className="text-[var(--ink-2)]">{what}</dd>
          </React.Fragment>
        ))}
      </dl>
    </section>
  );
}
