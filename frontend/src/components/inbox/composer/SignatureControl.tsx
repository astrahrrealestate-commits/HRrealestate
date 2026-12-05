"use client";

import React, { useState } from "react";
import { Check, Pencil, Plus, X } from "lucide-react";
import { cn } from "@/lib/utils";

interface SignatureControlProps {
  enabled: boolean;
  text: string;
  suggestedText?: string | null;
  onToggle: (next: boolean) => void;
  onChangeText: (next: string) => void;
  compact?: boolean;
}

/**
 * Per-email flexible signature toggle + inline editor for Gmail drafts, replies, forwards, and compose windows.
 */
export function SignatureControl({
  enabled,
  text,
  suggestedText,
  onToggle,
  onChangeText,
  compact = false,
}: SignatureControlProps) {
  const [editing, setEditing] = useState(false);
  const cleanText = text.trim();
  const active = enabled && Boolean(cleanText);
  const previewLine = cleanText.replace(/\s*\n+\s*/g, " · ");

  const handleEnable = () => {
    if (!cleanText && suggestedText) {
      onChangeText(suggestedText);
      onToggle(true);
      return;
    }
    onToggle(true);
    if (!cleanText) setEditing(true);
  };

  return (
    <div className={cn("space-y-1.5", compact ? "text-[11.5px]" : "text-[12px]")}>
      <div className="flex items-center gap-1.5 flex-wrap">
        {active ? (
          <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-[var(--line)] bg-[var(--bg)] text-[var(--ink-2)] max-w-full">
            <Check className="w-3 h-3 text-emerald-600 shrink-0 stroke-[2.4]" />
            <span className="font-medium text-[var(--ink)] shrink-0">Signature:</span>
            <span className="truncate max-w-[220px] text-[var(--ink-3)]">{previewLine}</span>
            <button
              type="button"
              onClick={() => setEditing((v) => !v)}
              title="Edit signature for this email"
              aria-label="Edit signature"
              className="p-0.5 rounded hover:bg-[var(--selected)] text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer shrink-0"
            >
              <Pencil className="w-3 h-3" />
            </button>
            <button
              type="button"
              onClick={() => {
                onToggle(false);
                setEditing(false);
              }}
              title="Remove signature from this email"
              aria-label="Remove signature"
              className="p-0.5 rounded hover:bg-[var(--selected)] text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer shrink-0"
            >
              <X className="w-3 h-3" />
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={handleEnable}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full border border-dashed border-[var(--line)] hover:border-[var(--ink-3)] text-[var(--ink-3)] hover:text-[var(--ink)] transition-colors cursor-pointer"
          >
            <Plus className="w-3 h-3" />
            <span>Add signature</span>
          </button>
        )}
      </div>

      {editing && (
        <div className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-2.5 space-y-1.5 max-w-sm">
          <div className="flex items-center justify-between gap-2 text-[11px] text-[var(--ink-3)]">
            <span>Signature for this email only</span>
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="font-semibold text-[var(--ink-2)] hover:text-[var(--ink)] cursor-pointer"
            >
              Done
            </button>
          </div>
          <textarea
            rows={3}
            maxLength={1000}
            value={text}
            onChange={(e) => {
              onChangeText(e.target.value);
              if (!enabled && e.target.value.trim()) onToggle(true);
            }}
            placeholder={"Harjot Singh\n+31 6 1234 5678"}
            className="w-full px-2.5 py-1.5 text-[12px] rounded-lg border border-[var(--line)] bg-[var(--pane)] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:border-[var(--ink-2)] resize-y leading-relaxed"
          />
        </div>
      )}
    </div>
  );
}
