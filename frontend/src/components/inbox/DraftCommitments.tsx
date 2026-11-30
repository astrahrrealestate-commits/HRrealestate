"use client";

import React, { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, ShieldAlert, X } from "lucide-react";
import { cn } from "@/lib/utils";

interface DraftCommitmentsProps {
  commitments?: readonly string[] | null;
  defaultOpen?: boolean;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  dropUp?: boolean;
  align?: "left" | "right";
}

/**
 * Compact floating trigger pill for a draft's commitments; opens an absolute floating review card
 * so sibling toolbar controls never shift or wrap.
 */
export function DraftCommitments({
  commitments,
  defaultOpen = false,
  open: controlledOpen,
  onOpenChange,
  dropUp = true,
  align = "left",
}: DraftCommitmentsProps) {
  const items = (commitments ?? []).map((c) => c.trim()).filter(Boolean);
  const [internalOpen, setInternalOpen] = useState(defaultOpen);
  const containerRef = useRef<HTMLDivElement>(null);

  const isControlled = controlledOpen !== undefined;
  const open = isControlled ? controlledOpen : internalOpen;

  const setOpen = (next: boolean) => {
    if (!isControlled) setInternalOpen(next);
    onOpenChange?.(next);
  };

  useEffect(() => {
    if (!open) return;
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", handleClickOutside);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [open]);

  if (items.length === 0) return null;

  return (
    <div ref={containerRef} data-testid="draft-commitments" className="relative inline-block select-none">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        className="inline-flex items-center gap-1.5 rounded-full border border-amber-300/90 bg-amber-50/90 hover:bg-amber-100/80 px-2.5 py-1 text-[11px] font-semibold text-amber-900 shadow-2xs transition-colors cursor-pointer whitespace-nowrap"
      >
        <ShieldAlert className="w-3.5 h-3.5 text-amber-600 shrink-0" />
        <span>Commitments ({items.length})</span>
        {open ? (
          <ChevronDown className="w-3 h-3 text-amber-700 shrink-0" />
        ) : (
          <ChevronRight className="w-3 h-3 text-amber-700 shrink-0" />
        )}
      </button>

      {open && (
        <div
          className={cn(
            "absolute z-50 w-80 sm:w-96 max-w-[calc(100vw-32px)] rounded-xl border border-amber-300/90 bg-amber-50 p-3 text-[11.5px] text-[var(--ink-2)] shadow-xl space-y-1.5",
            dropUp ? "bottom-full mb-1.5" : "top-full mt-1.5",
            align === "right" ? "right-0" : "left-0"
          )}
        >
          <div className="flex items-center justify-between gap-2">
            <span className="font-semibold text-[10.5px] uppercase tracking-wider text-amber-900/80">
              Commitments in this reply
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close commitments"
              className="p-0.5 rounded-full text-amber-800/70 hover:text-amber-950 hover:bg-amber-200/50 cursor-pointer"
            >
              <X className="w-3 h-3" />
            </button>
          </div>
          <ul className="list-disc pl-4 space-y-1 text-[var(--ink)] leading-snug max-h-[260px] overflow-y-auto">
            {items.map((item, idx) => (
              <li key={`${idx}-${item}`}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
