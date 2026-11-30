"use client";

import React, { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  Database,
  FileText,
  Globe,
  Layers,
  Mail,
  Ticket,
  X,
} from "lucide-react";
import { cn } from "@/lib/utils";

export interface DraftSourcesToggleProps {
  sources?: string[];
  cardDark?: boolean;
  className?: string;
  align?: "left" | "right";
  dropUp?: boolean;
}

export function DraftSourcesToggle({
  sources = [],
  cardDark = false,
  className,
  align = "left",
  dropUp = true, // By default open upwards so it never clips on bottom-docked composers
}: DraftSourcesToggleProps) {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  // Close popover when clicking outside or pressing Escape
  useEffect(() => {
    if (!isOpen) return;

    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setIsOpen(false);
      }
    };

    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  // Categorize verified sources that were actually used
  const categorized = React.useMemo(() => {
    const raw = (sources || []).filter(Boolean);
    const db: string[] = [];
    const mail: string[] = [];
    const tickets: string[] = [];
    const docs: string[] = [];
    const web: { label: string; url?: string }[] = [];

    for (const s of raw) {
      const lower = s.toLowerCase();
      if (
        s.startsWith("http://") ||
        s.startsWith("https://") ||
        lower.startsWith("web:") ||
        lower.includes("www.") ||
        lower.includes(".nl/") ||
        lower.includes(".com/")
      ) {
        const clean = s.replace(/^web:\s*/i, "").trim();
        let label = clean;
        try {
          const parsed = new URL(clean.startsWith("http") ? clean : `https://${clean}`);
          label = parsed.hostname.replace(/^www\./, "");
        } catch {
          label = clean;
        }
        web.push({ label, url: clean.startsWith("http") ? clean : `https://${clean}` });
      } else if (
        lower.startsWith("linked ticket:") ||
        lower.startsWith("linked case:") ||
        lower.startsWith("ticket:") ||
        lower.startsWith("case:")
      ) {
        const clean = s.replace(/^(linked ticket|linked case|ticket|case):\s*/i, "").trim();
        tickets.push(clean);
      } else if (
        lower.startsWith("email thread:") ||
        lower.startsWith("sender history:") ||
        lower.startsWith("email:") ||
        lower.startsWith("mail:")
      ) {
        const clean = s.replace(/^(email thread|sender history|email|mail):\s*/i, "").trim();
        mail.push(clean);
      } else if (
        lower.startsWith("document:") ||
        lower.startsWith("attachment:") ||
        lower.includes(".pdf") ||
        lower.includes(".doc") ||
        lower.includes("contract") ||
        lower.includes("lease document") ||
        lower.includes("handbook") ||
        lower.includes("overeenkomst")
      ) {
        const clean = s.replace(/^(document|attachment):\s*/i, "").trim();
        docs.push(clean);
      } else if (lower.startsWith("database:") || lower.startsWith("db:")) {
        const clean = s.replace(/^(database|db):\s*/i, "").trim();
        db.push(clean);
      } else {
        db.push(s);
      }
    }

    return { db, mail, tickets, docs, web };
  }, [sources]);

  const totalSources =
    categorized.db.length +
    categorized.mail.length +
    categorized.tickets.length +
    categorized.docs.length +
    categorized.web.length;

  // Render ONLY if actual sources were used while drafting
  if (totalSources === 0) return null;

  return (
    <div
      ref={containerRef}
      className={cn("relative inline-block select-none", className)}
    >
      {/* Clean monochrome trigger button */}
      <button
        type="button"
        onClick={() => setIsOpen((prev) => !prev)}
        aria-expanded={isOpen}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold transition-all cursor-pointer shadow-2xs border",
          isOpen
            ? "border-zinc-300 dark:border-zinc-600 bg-zinc-100 dark:bg-zinc-700 text-zinc-900 dark:text-zinc-100"
            : cardDark
            ? "border-zinc-700 bg-zinc-800/90 hover:bg-zinc-700 text-zinc-200"
            : "border-zinc-200 bg-white hover:bg-zinc-50 hover:border-zinc-300 text-zinc-700"
        )}
        title="View data sources and verified research used for drafting this message"
      >
        <Layers className="w-3.5 h-3.5 text-zinc-500 dark:text-zinc-400 shrink-0" />
        <span>Sources ({totalSources})</span>
        <ChevronDown
          className={cn(
            "w-3 h-3 text-zinc-400 transition-transform duration-150 shrink-0",
            isOpen && (dropUp ? "rotate-0" : "rotate-180")
          )}
        />
      </button>

      {/* Floating Dropdown Popover (opens upward by default on bottom-docked composer) */}
      {isOpen && (
        <div
          className={cn(
            "absolute z-50 w-80 max-w-[calc(100vw-32px)] rounded-xl border p-3 shadow-xl backdrop-blur-sm space-y-2 text-[11.5px]",
            dropUp ? "bottom-full mb-1.5" : "top-full mt-1.5",
            align === "right" ? "right-0" : "left-0",
            cardDark
              ? "border-zinc-700/90 bg-[#1a1f26] text-zinc-100 shadow-black/40"
              : "border-zinc-200 bg-white text-zinc-800 shadow-zinc-900/10"
          )}
        >
          {/* Popover Header */}
          <div className="flex items-center justify-between pb-1.5 border-b border-zinc-100 dark:border-zinc-800">
            <span className="text-[10.5px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
              Information Sources & Logic
            </span>
            <button
              type="button"
              onClick={() => setIsOpen(false)}
              className="p-1 rounded-md text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors cursor-pointer"
              aria-label="Close sources"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Categorized Source Items - Clean monochrome style (no loud rainbow colors) */}
          <div className="space-y-1.5 max-h-[300px] overflow-y-auto pr-0.5">
            {categorized.tickets.length > 0 && (
              <div className="flex items-start gap-2 p-2 rounded-lg bg-zinc-50 dark:bg-zinc-800/50 border border-zinc-200/70 dark:border-zinc-700/60">
                <Ticket className="w-3.5 h-3.5 text-zinc-600 dark:text-zinc-400 mt-0.5 shrink-0" />
                <div className="leading-snug min-w-0">
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                    Linked Case / Ticket
                  </div>
                  <div className="text-zinc-700 dark:text-zinc-300 break-words mt-0.5">
                    {categorized.tickets.join(", ")}
                  </div>
                </div>
              </div>
            )}

            {categorized.mail.length > 0 && (
              <div className="flex items-start gap-2 p-2 rounded-lg bg-zinc-50 dark:bg-zinc-800/50 border border-zinc-200/70 dark:border-zinc-700/60">
                <Mail className="w-3.5 h-3.5 text-zinc-600 dark:text-zinc-400 mt-0.5 shrink-0" />
                <div className="leading-snug min-w-0">
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                    Email Thread History
                  </div>
                  <div className="text-zinc-700 dark:text-zinc-300 break-words mt-0.5">
                    {categorized.mail.join(", ")}
                  </div>
                </div>
              </div>
            )}

            {categorized.db.length > 0 && (
              <div className="flex items-start gap-2 p-2 rounded-lg bg-zinc-50 dark:bg-zinc-800/50 border border-zinc-200/70 dark:border-zinc-700/60">
                <Database className="w-3.5 h-3.5 text-zinc-600 dark:text-zinc-400 mt-0.5 shrink-0" />
                <div className="leading-snug min-w-0">
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                    Database & Portfolio Records
                  </div>
                  <div className="text-zinc-700 dark:text-zinc-300 break-words mt-0.5">
                    {categorized.db.join(", ")}
                  </div>
                </div>
              </div>
            )}

            {categorized.docs.length > 0 && (
              <div className="flex items-start gap-2 p-2 rounded-lg bg-zinc-50 dark:bg-zinc-800/50 border border-zinc-200/70 dark:border-zinc-700/60">
                <FileText className="w-3.5 h-3.5 text-zinc-600 dark:text-zinc-400 mt-0.5 shrink-0" />
                <div className="leading-snug min-w-0">
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                    Documents & Contracts
                  </div>
                  <div className="text-zinc-700 dark:text-zinc-300 break-words mt-0.5">
                    {categorized.docs.join(", ")}
                  </div>
                </div>
              </div>
            )}

            {categorized.web.length > 0 && (
              <div className="flex items-start gap-2 p-2 rounded-lg bg-zinc-50 dark:bg-zinc-800/50 border border-zinc-200/70 dark:border-zinc-700/60">
                <Globe className="w-3.5 h-3.5 text-zinc-600 dark:text-zinc-400 mt-0.5 shrink-0" />
                <div className="leading-snug min-w-0">
                  <div className="font-semibold text-zinc-900 dark:text-zinc-100">
                    External Web Research
                  </div>
                  <div className="text-zinc-700 dark:text-zinc-300 break-words mt-0.5">
                    {categorized.web.map((w, idx) => (
                      <span key={idx}>
                        {w.url ? (
                          <a
                            href={w.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="underline hover:text-zinc-900 dark:hover:text-white font-medium"
                          >
                            {w.label}
                          </a>
                        ) : (
                          w.label
                        )}
                        {idx < categorized.web.length - 1 ? ", " : ""}
                      </span>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
