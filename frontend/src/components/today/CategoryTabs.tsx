"use client";

import React from "react";
import { cn } from "@/lib/utils";
import type { CategorySummaryItem } from "@/lib/api";
import { tabDisplay, type BusinessCategory } from "@/lib/categories";
import { useLanguage } from "@/context/LanguageContext";
import { categoryLabel } from "@/lib/categoryLabels";

interface CategoryTabsProps {
  summaries: readonly CategorySummaryItem[];
  activeCategory: BusinessCategory;
  onSelect: (category: BusinessCategory) => void;
}

export function CategoryTabs({
  summaries,
  activeCategory,
  onSelect,
}: CategoryTabsProps) {
  const { language } = useLanguage();
  const lang = language === "nl" ? "nl" : "en";

  return (
    <div
      role="tablist"
      aria-label="Business categories"
      className="flex items-center gap-1 overflow-x-auto no-scrollbar pb-0.5"
    >
      {summaries.map((summary) => {
        const isActive = summary.category === activeCategory;
        const { count, hasUrgent } = tabDisplay(summary);
        const label = categoryLabel(summary.category, lang) ?? summary.label;
        const hasEmergency = (summary.emergency ?? 0) > 0;
        return (
          <button
            key={summary.category}
            type="button"
            role="tab"
            aria-selected={isActive}
            data-category={summary.category}
            onClick={() => onSelect(summary.category as BusinessCategory)}
            className={cn(
              "inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[13px] font-medium transition-all whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ink)]",
              isActive
                ? "bg-[var(--ink)] text-white font-semibold shadow-2xs"
                : "text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)]"
            )}
          >
            <span>{label}</span>
            {count !== null && (
              <span
                className={cn(
                  "tabular-nums text-[11px] font-semibold",
                  isActive ? "text-white/85" : "text-[var(--ink-3)]"
                )}
              >
                {count}
              </span>
            )}
            {hasUrgent && (
              <span
                aria-label={hasEmergency ? "emergency" : "urgent"}
                className={cn(
                  "w-1.5 h-1.5 rounded-full",
                  hasEmergency
                    ? isActive
                      ? "bg-rose-400"
                      : "bg-[#E14D12]"
                    : isActive
                      ? "bg-amber-300"
                      : "bg-[var(--accent)]"
                )}
              />
            )}
          </button>
        );
      })}
    </div>
  );
}
