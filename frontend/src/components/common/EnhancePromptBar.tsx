"use client";

import React, { useEffect, useRef, useState } from "react";
import { ArrowRight, Loader2, Sparkles } from "lucide-react";
import { cn } from "@/lib/utils";

function syncTextareaHeight(
  el: HTMLTextAreaElement | null,
  maxHeightPx: number,
  pinCursorEnd = false
): void {
  if (!el) return;
  el.style.height = "auto";
  const nextHeight = Math.min(el.scrollHeight, maxHeightPx);
  el.style.height = `${nextHeight}px`;
  el.style.overflowY = el.scrollHeight > maxHeightPx ? "auto" : "hidden";
  if (pinCursorEnd && el.scrollHeight > maxHeightPx) {
    el.scrollTop = el.scrollHeight;
  }
}

export interface EnhancePromptBarProps {
  currentText: string;
  onEnhanced: (enhancedText: string, variants?: string[]) => void;
  onEnhanceApi: (
    instruction: string,
    currentText: string
  ) => Promise<{ ok: boolean; enhancedText?: string; variants?: string[]; problem?: string; sourcesUsed?: string[] }>;
  placeholder?: string;
  className?: string;
  compact?: boolean;
  flat?: boolean;
  value?: string;
  onValueChange?: (val: string) => void;
  onInputFocus?: () => void;
  isListening?: boolean;
  onStopListening?: () => void;
}

export function EnhancePromptBar({
  currentText,
  onEnhanced,
  onEnhanceApi,
  placeholder,
  className,
  compact = false,
  flat = false,
  value,
  onValueChange,
  onInputFocus,
  isListening = false,
  onStopListening,
}: EnhancePromptBarProps) {
  const [internalInstruction, setInternalInstruction] = useState("");
  const instruction = value !== undefined ? value : internalInstruction;
  const setInstruction = (next: string) => {
    if (onValueChange) onValueChange(next);
    if (value === undefined) setInternalInstruction(next);
  };
  const [isEnhancing, setIsEnhancing] = useState(false);
  const [enhanceError, setEnhanceError] = useState<string | null>(null);
  const [enhanceSources, setEnhanceSources] = useState<string[]>([]);
  const [lastEnhance, setLastEnhance] = useState<{ from: string; to: string } | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const hasDraft = Boolean(currentText && currentText.trim());

  useEffect(() => {
    syncTextareaHeight(textareaRef.current, 120, isListening);
  }, [instruction, isListening]);

  const handleEnhance = async (overrideInstruction?: string) => {
    const rawInstruction = (overrideInstruction || instruction).trim();
    if (hasDraft && !rawInstruction && !overrideInstruction) return;
    if (isEnhancing) return;

    if (isListening && onStopListening) onStopListening();
    setIsEnhancing(true);
    setEnhanceError(null);

    const defaultInstruction = hasDraft
      ? "Improve clarity, tone, and completeness while keeping all facts accurate."
      : "Draft a helpful, professional reply based on this message and thread context.";
    const activeInstruction = rawInstruction || defaultInstruction;

    try {
      const res = await onEnhanceApi(activeInstruction, currentText);
      if (res.ok && res.enhancedText) {
        setLastEnhance({ from: currentText, to: res.enhancedText });
        onEnhanced(res.enhancedText, res.variants);
        setInstruction("");
        setEnhanceSources(res.sourcesUsed || []);
      } else {
        setEnhanceError(res.problem || (hasDraft ? "Could not enhance draft." : "Could not generate draft."));
      }
    } catch {
      setEnhanceError(hasDraft ? "Enhance request timed out or failed." : "Draft request timed out or failed.");
    } finally {
      setIsEnhancing(false);
    }
  };

  return (
    <div
      className={cn(
        flat
          ? "bg-[var(--bg,#f8fafc)]/60 px-3 py-2 flex flex-col gap-1.5 border-t border-[var(--line,#e2e8f0)]"
          : "rounded-xl border border-[var(--line,#e2e8f0)] bg-[var(--bg,#f8fafc)]/70 p-2 sm:p-2.5 flex flex-col gap-1.5 transition-all focus-within:border-[var(--accent,#1a73e8)]",
        className
      )}
    >
      <div className="flex items-start gap-2">
        <Sparkles className="w-3.5 h-3.5 text-[#1a73e8] mt-1 shrink-0" />
        <textarea
          ref={textareaRef}
          rows={1}
          value={instruction}
          onFocus={onInputFocus}
          onChange={(e) => {
            setInstruction(e.target.value);
            setEnhanceError(null);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void handleEnhance();
            }
          }}
          placeholder={
            !hasDraft
              ? "Optional instructions (or leave blank to auto-draft)..."
              : compact
                ? "Enhance draft (e.g. shorter)..."
                : placeholder || "Enhance draft (e.g. shorter, check lease, more formal)..."
          }
          disabled={isEnhancing}
          className="w-full min-h-[24px] max-h-[120px] bg-transparent text-[12.5px] leading-snug py-0.5 text-[var(--ink,#0f172a)] placeholder:text-[var(--ink-3,#94a3b8)] focus:outline-none resize-none overflow-y-auto"
        />
      </div>

      <div className="flex items-center justify-between gap-2 flex-wrap pt-0.5">
        <div className="flex items-center gap-1 flex-wrap min-w-0">
          {!instruction.trim() && !isEnhancing && (
            <>
              {hasDraft ? (
                (["Shorter", "Firmer", "More polite"] as const).map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    onClick={() => void handleEnhance(chip)}
                    className="text-[11px] font-medium px-2 py-0.5 rounded-full text-[var(--ink-2,#475569)] hover:text-[var(--ink,#0f172a)] hover:bg-[var(--selected,#e2e8f0)]/60 cursor-pointer whitespace-nowrap transition-colors"
                  >
                    {chip}
                  </button>
                ))
              ) : (
                (["Follow-up", "Request info", "Confirm inspection"] as const).map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    onClick={() => {
                      setInstruction(chip);
                      void handleEnhance(chip);
                    }}
                    className="text-[11px] font-medium px-2 py-0.5 rounded-full text-[var(--ink-2,#475569)] hover:text-[var(--ink,#0f172a)] hover:bg-[var(--selected,#e2e8f0)]/60 cursor-pointer whitespace-nowrap transition-colors"
                  >
                    {chip}
                  </button>
                ))
              )}
            </>
          )}
          {enhanceError && <span className="text-[11px] text-red-600 font-medium">{enhanceError}</span>}
          {!enhanceError && enhanceSources.length > 0 && (
            <div className="flex items-center gap-1 flex-wrap">
              <span className="text-[10.5px] text-[var(--ink-3,#94a3b8)] font-medium">Sources:</span>
              {enhanceSources.slice(0, 3).map((src) => (
                <span
                  key={src}
                  className="px-2 py-0.5 rounded-full bg-white dark:bg-[var(--pane,#ffffff)] border border-[var(--line,#e2e8f0)] text-[10px] text-[var(--ink-2,#475569)] truncate max-w-[150px]"
                  title={src}
                >
                  {src}
                </span>
              ))}
            </div>
          )}
          {lastEnhance && currentText === lastEnhance.to && (
            <button
              type="button"
              onClick={() => {
                onEnhanced(lastEnhance.from);
                setLastEnhance(null);
              }}
              className="text-[11px] text-[var(--ink-3,#94a3b8)] underline hover:text-[var(--ink,#0f172a)] cursor-pointer shrink-0 ml-1"
            >
              Undo
            </button>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0 ml-auto">
          <button
            type="button"
            onClick={() => void handleEnhance()}
            disabled={isEnhancing || (hasDraft && !instruction.trim())}
            className={cn(
              "px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all inline-flex items-center gap-1 shrink-0 cursor-pointer ml-0.5",
              !isEnhancing && (!hasDraft || instruction.trim())
                ? "bg-[#1a73e8] text-white hover:bg-[#1557b0]"
                : "bg-slate-200 dark:bg-slate-700 text-slate-500 cursor-not-allowed opacity-70"
            )}
          >
            {isEnhancing ? (
              <>
                <Loader2 className="w-3 h-3 animate-spin" />
                <span>{hasDraft ? "Enhancing..." : "Drafting..."}</span>
              </>
            ) : (
              <>
                <Sparkles className="w-3 h-3" />
                <span>{hasDraft ? "Enhance" : "Create AI Draft"}</span>
              </>
            )}
          </button>
        </div>
      </div>
    </div>
  );
}
