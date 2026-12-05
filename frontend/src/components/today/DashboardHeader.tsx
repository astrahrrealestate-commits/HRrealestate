"use client";

import React, { useState } from "react";
import Link from "next/link";
import { ChevronDown, Sparkles } from "lucide-react";
import type { BriefingPayload } from "@/hooks/useDashboardData";
import { useLanguage } from "@/context/LanguageContext";
import { pickPriorityBriefItems } from "@/lib/dashboardFormat";
import { cn } from "@/lib/utils";

interface DashboardHeaderProps {
  clientDay: string | null;
  syncedTime: string | null;
  firstName: string;
  briefingKind: "daily" | "weekly";
  onChangeBriefingKind: (kind: "daily" | "weekly") => void;
  briefingData: BriefingPayload | null;
  countsKnown: boolean;
  needsYouCount: number;
  urgentCount: number;
  urgentHref: string;
  dueRemindersCount: number;
  sentThisWeekKnown: boolean;
  sentThisWeekCount: number;
}

export function DashboardHeader({
  clientDay,
  syncedTime,
  firstName,
  briefingKind,
  onChangeBriefingKind,
  briefingData,
  countsKnown,
  needsYouCount,
  urgentCount,
  urgentHref,
  dueRemindersCount,
  sentThisWeekKnown,
  sentThisWeekCount,
}: DashboardHeaderProps) {
  const { t } = useLanguage();
  const [isExpanded, setIsExpanded] = useState(false);
  const priorityItems = pickPriorityBriefItems(briefingData?.sections, 3);
  const hasSections = Boolean(briefingData?.sections && briefingData.sections.length > 0);

  return (
    <header className="space-y-3 border-b border-[var(--line)] pb-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
        <div>
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[12px] font-medium text-[var(--ink-3)] tracking-tight">
            <span>{clientDay ? `${clientDay} · Amsterdam (CET)` : "Amsterdam (CET)"}</span>
            {syncedTime && (
              <>
                <span aria-hidden="true" className="text-[var(--line-2)]">·</span>
                <span className="font-mono tabular-nums text-[11.5px]">
                  {t("today.synced_at")} {syncedTime}
                </span>
              </>
            )}
            {sentThisWeekKnown && (
              <>
                <span aria-hidden="true" className="text-[var(--line-2)]">·</span>
                <Link
                  href="/sent"
                  className="font-mono tabular-nums text-[11.5px] text-[var(--ink-2)] hover:text-[var(--ink)] hover:underline underline-offset-4"
                >
                  {sentThisWeekCount} {t("today.sent_this_week")}
                </Link>
              </>
            )}
          </div>
          <h1 className="font-heading font-bold text-[24px] sm:text-[28px] text-[var(--ink)] tracking-tight leading-tight mt-0.5">
            {briefingKind === "daily" ? t("today.hey") : t("today.weekly_review")}
            {firstName ? `, ${firstName}` : ""}
          </h1>
        </div>

        <div className="inline-flex rounded-lg bg-[var(--selected)]/70 p-0.5 text-xs font-medium shrink-0 self-start sm:self-auto">
          <button
            type="button"
            onClick={() => onChangeBriefingKind("daily")}
            className={cn(
              "px-2.5 py-1 rounded-md transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ink)]",
              briefingKind === "daily"
                ? "bg-white text-[var(--ink)] font-semibold shadow-2xs"
                : "text-[var(--ink-2)] hover:text-[var(--ink)]"
            )}
          >
            {t("today.daily_pulse")}
          </button>
          <button
            type="button"
            onClick={() => onChangeBriefingKind("weekly")}
            className={cn(
              "px-2.5 py-1 rounded-md transition-all cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ink)]",
              briefingKind === "weekly"
                ? "bg-white text-[var(--ink)] font-semibold shadow-2xs"
                : "text-[var(--ink-2)] hover:text-[var(--ink)]"
            )}
          >
            {t("today.weekly_recap")}
          </button>
        </div>
      </div>

      {/* Astra Priority Briefing Card + Breakdown Toggle */}
      <div className="space-y-2">
        <div
          data-testid="astra-briefing-card"
          className="rounded-xl border border-[#DCE7F3] bg-[#F4F8FD] px-4 py-3.5 sm:px-5 sm:py-4 space-y-2.5"
        >
          <div className="flex items-center gap-1.5 text-[12px] font-medium text-[var(--ink-3)]">
            <Sparkles className="w-3.5 h-3.5 text-[var(--accent)] stroke-[1.75] shrink-0" />
            <span>{t("today.astra_briefing")}</span>
          </div>

          {priorityItems.length > 0 ? (
            <ul className="space-y-1.5 text-[13px] text-[var(--ink-2)] leading-snug">
              {priorityItems.map((sec, idx) => {
                const targetHref = sec.threadId ? `/inbox?thread=${sec.threadId}` : sec.href;
                return (
                  <li key={`${sec.category}-${idx}`} className="flex items-start gap-2">
                    <span
                      aria-hidden="true"
                      className="mt-[7px] w-1.5 h-1.5 rounded-full bg-[var(--ink)] shrink-0"
                    />
                    <span className="min-w-0">
                      {targetHref ? (
                        <Link
                          href={targetHref}
                          className="font-semibold text-[var(--ink)] hover:underline underline-offset-4"
                        >
                          {sec.headline}
                        </Link>
                      ) : (
                        <span className="font-semibold text-[var(--ink)]">{sec.headline}</span>
                      )}
                      {sec.details ? <span>: {sec.details}</span> : null}
                    </span>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-[13px] text-[var(--ink-2)] leading-relaxed">
              {briefingData?.summarySentence ? (
                <span>{briefingData.summarySentence} </span>
              ) : (
                <span>{t("today.live_desk_prefix")} </span>
              )}
              {countsKnown ? (
                <Link
                  href="/inbox?tab=needs_you"
                  className="font-semibold text-[var(--ink)] hover:underline underline-offset-4 whitespace-nowrap tabular-nums"
                >
                  {needsYouCount} {t("today.emails_need_reply")}
                </Link>
              ) : (
                <span className="text-[var(--ink-3)] whitespace-nowrap">{t("today.counting")}</span>
              )}
              {countsKnown && urgentCount > 0 ? (
                <>
                  ,{" "}
                  <Link
                    href={urgentHref}
                    className="font-semibold text-[var(--accent-ink)] hover:underline underline-offset-4 whitespace-nowrap tabular-nums"
                  >
                    {urgentCount} {urgentCount === 1 ? t("today.is_urgent") : t("today.are_urgent")}
                  </Link>
                </>
              ) : null}
              {dueRemindersCount > 0 ? (
                <>
                  ,{" "}
                  <span className="font-semibold text-[var(--ink)] whitespace-nowrap tabular-nums">
                    {dueRemindersCount}{" "}
                    {dueRemindersCount === 1 ? t("today.reminder_due") : t("today.reminders_due")}
                  </span>
                </>
              ) : null}
              .
            </p>
          )}
        </div>

        {hasSections && (
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => setIsExpanded((prev) => !prev)}
              className="text-xs font-medium text-[var(--ink-2)] hover:text-[var(--ink)] inline-flex items-center gap-1 cursor-pointer py-1 px-2 rounded-md hover:bg-[var(--selected)] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ink)]"
            >
              <span>{isExpanded ? t("today.hide_breakdown") : t("today.breakdown")}</span>
              <ChevronDown
                className={cn("w-3.5 h-3.5 transition-transform duration-150 stroke-[1.5]", isExpanded && "rotate-180")}
              />
            </button>
          </div>
        )}
      </div>

      {isExpanded && briefingData && (
        <div className="p-4 sm:p-5 bg-white border border-[var(--line)] rounded-xl divide-y divide-[var(--line)]/60 text-xs space-y-3.5">
          {briefingData.executiveSummary && (
            <div className="pb-3.5 space-y-1">
              <span className="font-semibold uppercase tracking-wider text-[10px] text-[var(--accent-ink)] font-mono">
                {briefingKind === "daily" ? t("today.morning_memo") : t("today.weekly_memo")}
              </span>
              <p className="text-[13px] text-[var(--ink)] leading-relaxed font-normal">
                {briefingData.executiveSummary}
              </p>
            </div>
          )}

          {briefingData.sections &&
            briefingData.sections.length > 0 &&
            Array.from(new Set(briefingData.sections.map((s) => s.category))).map((catName) => {
              const groupSections = briefingData.sections.filter((s) => s.category === catName);
              return (
                <div key={catName} className="py-3.5 first:pt-0 last:pb-0 space-y-2">
                  <div className="flex items-center gap-2">
                    <span className="font-semibold uppercase tracking-wider text-[10px] text-[var(--ink-3)] font-mono">
                      {catName}
                    </span>
                    <span className="text-[10px] text-[var(--ink-3)]">·</span>
                    <span className="text-[10px] text-[var(--ink-3)] tabular-nums">
                      {groupSections.length} {groupSections.length === 1 ? "item" : "items"}
                    </span>
                  </div>

                  <div className="space-y-2">
                    {groupSections.map((sec, idx) => (
                      <div
                        key={idx}
                        className="flex flex-col sm:flex-row sm:items-start justify-between gap-2 p-2.5 rounded-lg bg-[var(--bg)]/60 hover:bg-[var(--bg)] border border-transparent hover:border-[var(--line)] transition-colors"
                      >
                        <div className="space-y-0.5 min-w-0 pr-2">
                          <div className="flex items-center gap-2">
                            {sec.urgency === "emergency" && (
                              <span className="inline-block w-1.5 h-1.5 rounded-full bg-[#E14D12] shrink-0" />
                            )}
                            {sec.urgency === "high" && (
                              <span className="inline-block w-1.5 h-1.5 rounded-full bg-[var(--accent)] shrink-0" />
                            )}
                            <h4 className="font-medium text-[13px] text-[var(--ink)] leading-snug">
                              {sec.headline}
                            </h4>
                          </div>
                          <p className="text-[12px] text-[var(--ink-2)] leading-relaxed pl-3.5">
                            {sec.details}
                          </p>
                        </div>

                        {(sec.threadId || sec.href) && (
                          <Link
                            href={sec.threadId ? `/inbox?thread=${sec.threadId}` : (sec.href as string)}
                            className="text-[11.5px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] hover:underline whitespace-nowrap self-start sm:self-center shrink-0 pl-3.5 sm:pl-0"
                          >
                            {sec.actionLabel || t("Open")} →
                          </Link>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              );
            })}
        </div>
      )}
    </header>
  );
}
