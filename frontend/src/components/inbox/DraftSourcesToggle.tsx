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
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}

export function DraftSourcesToggle({
  sources = [],
  cardDark = false,
  className,
  align = "left",
  dropUp = true, // By default open upwards so it never clips on bottom-docked composers
  open: controlledOpen,
  onOpenChange,
}: DraftSourcesToggleProps) {
  const [internalOpen, setInternalOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const isControlled = controlledOpen !== undefined;
  const isOpen = isControlled ? controlledOpen : internalOpen;
  const setIsOpen = (next: boolean | ((prev: boolean) => boolean)) => {
    const resolved = typeof next === "function" ? next(isOpen) : next;
    if (!isControlled) setInternalOpen(resolved);
    onOpenChange?.(resolved);
  };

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
        // Split comma-separated file names so each document is displayed on its own clean row
        const parts = clean
          .split(/,\s+(?=[^,]*\.[a-zA-Z0-9]{2,5}\b)/)
          .map((p) => p.trim())
          .filter(Boolean);
        docs.push(...(parts.length > 0 ? parts : [clean]));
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

  const sections: {
    key: string;
    label: string;
    icon: React.ReactNode;
    items: { text: string; url?: string }[];
  }[] = [];

  if (categorized.tickets.length > 0) {
    sections.push({
      key: "tickets",
      label: "Linked Case / Ticket",
      icon: <Ticket className="w-3.5 h-3.5 shrink-0" />,
      items: categorized.tickets.map((t) => ({ text: t })),
    });
  }
  if (categorized.mail.length > 0) {
    sections.push({
      key: "mail",
      label: "Email Thread History",
      icon: <Mail className="w-3.5 h-3.5 shrink-0" />,
      items: categorized.mail.map((m) => ({ text: m })),
    });
  }
  if (categorized.db.length > 0) {
    sections.push({
      key: "db",
      label: "Database & Portfolio Records",
      icon: <Database className="w-3.5 h-3.5 shrink-0" />,
      items: categorized.db.map((d) => ({ text: d })),
    });
  }
  if (categorized.docs.length > 0) {
    sections.push({
      key: "docs",
      label: "Documents & Contracts",
      icon: <FileText className="w-3.5 h-3.5 shrink-0" />,
      items: categorized.docs.map((d) => ({ text: d })),
    });
  }
  if (categorized.web.length > 0) {
    sections.push({
      key: "web",
      label: "External Web Research",
      icon: <Globe className="w-3.5 h-3.5 shrink-0" />,
      items: categorized.web.map((w) => ({ text: w.label, url: w.url })),
    });
  }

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
          "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer border",
          cardDark
            ? isOpen
              ? "border-zinc-500 bg-zinc-700 text-zinc-100"
              : "border-zinc-700 bg-zinc-800/90 hover:bg-zinc-700 text-zinc-200"
            : isOpen
            ? "border-[var(--line-2)] bg-[var(--selected)] text-[var(--ink)]"
            : "border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] text-[var(--ink-2)]"
        )}
        title="View data sources and verified research used for drafting this message"
      >
        <Layers className={cn("w-3.5 h-3.5 shrink-0", cardDark ? "text-zinc-300" : "text-[var(--ink-3)]")} />
        <span>Sources ({totalSources})</span>
        <ChevronDown
          className={cn(
            "w-3 h-3 transition-transform duration-150 shrink-0",
            cardDark ? "text-zinc-400" : "text-[var(--ink-3)]",
            isOpen && (dropUp ? "rotate-0" : "rotate-180")
          )}
        />
      </button>

      {/* Simple Unboxed Dropdown List (no colored cards or nested boxes) */}
      {isOpen && (
        <div
          className={cn(
            "absolute z-50 w-80 sm:w-96 max-w-[calc(100vw-32px)] rounded-xl border px-3.5 py-2.5 shadow-xl text-[12px]",
            dropUp ? "bottom-full mb-1.5" : "top-full mt-1.5",
            align === "right" ? "right-0" : "left-0",
            cardDark
              ? "border-zinc-700 bg-[#1a1f26] text-zinc-100 shadow-black/40"
              : "border-[var(--line)] bg-[var(--pane)] text-[var(--ink)] shadow-black/10"
          )}
        >
          {/* Popover Header */}
          <div
            className={cn(
              "flex items-center justify-between pb-2 mb-1 border-b",
              cardDark ? "border-zinc-800" : "border-[var(--line)]"
            )}
          >
            <span
              className={cn(
                "text-[10.5px] font-semibold uppercase tracking-wider",
                cardDark ? "text-zinc-400" : "text-[var(--ink-3)]"
              )}
            >
              Information Sources ({totalSources})
            </span>
            <button
              type="button"
              onClick={() => setIsOpen(false)}
              className={cn(
                "p-1 rounded-md transition-colors cursor-pointer",
                cardDark
                  ? "text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800"
                  : "text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)]"
              )}
              aria-label="Close sources"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>

          {/* Unboxed, divided list of source categories and individual items */}
          <div
            className={cn(
              "max-h-[300px] overflow-y-auto divide-y",
              cardDark ? "divide-zinc-800" : "divide-[var(--line)]"
            )}
          >
            {sections.map((section) => (
              <div key={section.key} className="py-2 first:pt-1 last:pb-1">
                <div
                  className={cn(
                    "flex items-center gap-1.5 text-[11px] font-semibold",
                    cardDark ? "text-zinc-200" : "text-[var(--ink)]"
                  )}
                >
                  <span className={cardDark ? "text-zinc-400" : "text-[var(--ink-3)]"}>
                    {section.icon}
                  </span>
                  <span>{section.label}</span>
                  {section.items.length > 1 && (
                    <span
                      className={cn(
                        "text-[10px] font-normal ml-auto",
                        cardDark ? "text-zinc-500" : "text-[var(--ink-3)]"
                      )}
                    >
                      {section.items.length}
                    </span>
                  )}
                </div>

                <ul className="mt-1 space-y-1 pl-5">
                  {section.items.map((item, idx) => (
                    <li
                      key={idx}
                      className={cn(
                        "text-[11.5px] leading-snug break-words list-disc",
                        cardDark ? "text-zinc-300 marker:text-zinc-600" : "text-[var(--ink-2)] marker:text-[var(--ink-3)]"
                      )}
                    >
                      {item.url ? (
                        <a
                          href={item.url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className={cn(
                            "underline underline-offset-2 font-medium transition-colors",
                            cardDark ? "hover:text-white" : "hover:text-[var(--ink)]"
                          )}
                        >
                          {item.text}
                        </a>
                      ) : (
                        <span>{item.text}</span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
