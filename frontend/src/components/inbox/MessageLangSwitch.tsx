"use client";

import React, { useState } from "react";
import { translateText } from "@/lib/api";
import { cn } from "@/lib/utils";

interface UseMessageTranslationParams {
  body: string;
  bodyHtml?: string | null;
  language?: "nl" | "en" | "unknown";
  cachedEnglish?: string;
  cachedDutch?: string;
}

/**
 * In-place NL / EN switch state for a single thread message.
 * Defaults to the message's original language and fetches/caches translation on switch.
 */
export function useMessageTranslation({
  body,
  bodyHtml,
  language,
  cachedEnglish,
  cachedDutch,
}: UseMessageTranslationParams) {
  const inferredSource: "nl" | "en" | null =
    language === "nl" || cachedEnglish
      ? "nl"
      : language === "en" || cachedDutch
        ? "en"
        : null;

  const [selectedLang, setSelectedLang] = useState<"nl" | "en" | null>(null);
  const [results, setResults] = useState<Record<string, string | null>>({});
  const [loadingKey, setLoadingKey] = useState<string | null>(null);

  const canSwitch = Boolean(inferredSource && body.trim());
  const sourceLang: "nl" | "en" = inferredSource ?? "nl";
  const activeLang: "nl" | "en" = canSwitch ? (selectedLang ?? sourceLang) : sourceLang;
  const isTranslated = canSwitch && activeLang !== sourceLang;

  const cacheKey = `${activeLang}|${body}`;
  const cached = activeLang === "en" ? cachedEnglish : cachedDutch;
  const translated = cached ?? results[cacheKey];
  const isLoading = isTranslated && loadingKey === cacheKey;
  const isFailed = isTranslated && !isLoading && !translated && cacheKey in results;

  const selectLang = async (target: "nl" | "en") => {
    setSelectedLang(target);
    if (!canSwitch || target === sourceLang) return;
    const key = `${target}|${body}`;
    const alreadyCached = (target === "en" ? cachedEnglish : cachedDutch) ?? results[key];
    if (alreadyCached || loadingKey === key) return;
    setLoadingKey(key);
    const res = await translateText(body, target);
    setResults((prev) => ({ ...prev, [key]: res?.text ?? null }));
    setLoadingKey((curr) => (curr === key ? null : curr));
  };

  const displayedBody = !isTranslated
    ? body
    : isLoading
      ? targetLoadingLabel(activeLang)
      : isFailed
        ? targetFailedLabel(activeLang)
        : translated || body;

  const displayedHtml = isTranslated ? null : bodyHtml;

  return {
    canSwitch,
    sourceLang,
    activeLang,
    isTranslated,
    selectLang,
    displayedBody,
    displayedHtml,
  };
}

function targetLoadingLabel(lang: "nl" | "en"): string {
  return lang === "nl" ? "Vertalen…" : "Translating…";
}

function targetFailedLabel(lang: "nl" | "en"): string {
  return lang === "nl"
    ? "Vertaling is nu niet beschikbaar."
    : "Translation is not available right now.";
}

interface MessageLangSwitchProps {
  activeLang: "nl" | "en";
  sourceLang: "nl" | "en";
  onSelect: (lang: "nl" | "en") => void;
  className?: string;
}

/** Compact NL / EN segmented switch matching the draft card header. */
export function MessageLangSwitch({
  activeLang,
  sourceLang,
  onSelect,
  className,
}: MessageLangSwitchProps) {
  return (
    <div
      role="group"
      aria-label="Message language"
      className={cn(
        "inline-flex items-center rounded-lg border border-[var(--line)] bg-[var(--pane)] p-0.5 shrink-0 select-none",
        className
      )}
    >
      {(["nl", "en"] as const).map((lang) => {
        const active = activeLang === lang;
        return (
          <button
            key={lang}
            type="button"
            aria-pressed={active}
            onClick={() => onSelect(lang)}
            title={
              lang === sourceLang
                ? `Show original (${lang.toUpperCase()})`
                : `Translate to ${lang.toUpperCase()}`
            }
            className={cn(
              "px-2.5 py-0.5 rounded-md text-[11.5px] font-semibold leading-snug transition-colors cursor-pointer uppercase",
              active
                ? "bg-[#0F172A] text-white"
                : "text-[var(--ink-2)] hover:text-[var(--ink)]"
            )}
          >
            {lang.toUpperCase()}
          </button>
        );
      })}
    </div>
  );
}
