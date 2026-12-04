"use client";

import { useState } from "react";
import { translateText } from "@/lib/api";
import type { DraftOption } from "@/types/dashboard";

/** The English meaning of a Dutch draft on mobile: the cached one when the draft has it, else translated on demand. */
export function useMobileEnglish(content: string, drafts: DraftOption[]) {
  const [isMobileEnOpen, setIsMobileEnOpen] = useState(false);
  const [mobileEnResults, setMobileEnResults] = useState<Record<string, string | null>>({});
  const [mobileEnLoadingText, setMobileEnLoadingText] = useState<string | null>(null);

  const currentCachedEn = drafts.find((d) => d.text.trim() === content.trim())?.englishMeaning;
  const mobileEnAvailable = drafts.some((d) => d.language === "nl") || Boolean(currentCachedEn);
  const mobileEnglishText = currentCachedEn ?? mobileEnResults[content];
  const mobileEnLoading = mobileEnLoadingText === content;
  const mobileEnFailed = !mobileEnLoading && !mobileEnglishText && content in mobileEnResults;

  const handleToggleMobileEn = async () => {
    const next = !isMobileEnOpen;
    setIsMobileEnOpen(next);
    if (next && !mobileEnglishText && !mobileEnLoading && content.trim()) {
      const targetText = content;
      setMobileEnLoadingText(targetText);
      const res = await translateText(targetText, "en");
      setMobileEnResults((prev) => ({ ...prev, [targetText]: res?.text ?? null }));
      setMobileEnLoadingText((cur) => (cur === targetText ? null : cur));
    }
  };

  return {
    isMobileEnOpen,
    setIsMobileEnOpen,
    mobileEnAvailable,
    mobileEnglishText,
    mobileEnLoading,
    mobileEnFailed,
    handleToggleMobileEn,
  };
}
