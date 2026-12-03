"use client";

import React, { useState, useEffect, useMemo, useCallback } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, ChevronDown, Sparkles } from "lucide-react";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { StatLine, StatItem } from "@/components/ui/StatLine";
import { CategoryDesk } from "@/components/today/CategoryDesk";
import { CalendarApprovalsCard } from "@/components/today/CalendarApprovalsCard";
import { BrixxAttentionCard } from "@/components/today/BrixxAttentionCard";
import { bindAskAstraContext, clearAskAstraContext } from "@/lib/askAstraContext";
import { formatLongDay } from "@/lib/clock";
import { cn, formatCurrency } from "@/lib/utils";
import {
  getDashboardAttention,
  getDashboardBriefing,
  getDashboardPulse,
  getInboxStats,
  syncGmailInbox,
  type AttentionItem,
  type InboxStats,
} from "@/lib/api";
import { usePolling } from "@/hooks/usePolling";
import { getPortfolio } from "@/lib/portfolioApi";
import type { PropertyComplex } from "@/types/portfolio";
import { PulseMetrics } from "@/types/dashboard";
import { useSuperAgent } from "@/context/SuperAgentContext";
import { useAuth } from "@/context/AuthContext";
import { useLanguage } from "@/context/LanguageContext";
import { useCachedState } from "@/hooks/useCachedState";

interface BriefingPayload {
  headline: string;
  summarySentence: string;
  executiveSummary?: string;
  sections: Array<{
    category: string;
    headline: string;
    details: string;
    urgency: string;
    threadId?: string | null;
    href?: string | null;
    actionLabel?: string | null;
  }>;
}

export default function TodayPage() {
  const router = useRouter();
  const superAgent = useSuperAgent();
  const { setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo } = superAgent;
  useEffect(
    // Leaving the dashboard forgets the item Astra was asked about, or the next page would ask about it.
    () => () =>
      clearAskAstraContext({ setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo }),
    [setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo]
  );
  const { user, canAccess } = useAuth();
  const { t } = useLanguage();

  // Live backend state (never seed demo metrics when offline)
  const [inboxStats, setInboxStats] = useCachedState<InboxStats | null>("today.inboxStats", null);
  const [attentionItems, setAttentionItems] = useCachedState<AttentionItem[]>("today.attention", []);
  const [attentionTotal, setAttentionTotal] = useCachedState<number>("today.attentionTotal", 0);
  const [urgentBrixx, setUrgentBrixx] = useCachedState<number>("today.urgentBrixx", 0);
  const [metrics, setMetrics] = useCachedState<PulseMetrics | null>("today.metrics", null);
  const [portfolio, setPortfolio] = useCachedState<PropertyComplex[] | null>("today.portfolio", null);
  const [briefingKind, setBriefingKind] = useState<"daily" | "weekly">("daily");
  const [briefings, setBriefings] = useCachedState<Partial<Record<"daily" | "weekly", BriefingPayload>>>("today.briefing", {});
  const briefingData = briefings[briefingKind] ?? null;
  const [isBriefingExpanded, setIsBriefingExpanded] = useState<boolean>(false);
  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const [toastMessage, setToastMessage] = useState<string | null>(null);
  const [clientDay, setClientDay] = useState<string | null>(null);

  const showToast = useCallback((msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(null), 3200);
  }, []);

  useEffect(() => {
    const id = requestAnimationFrame(() => {
      setClientDay(formatLongDay(new Date()));
    });
    return () => cancelAnimationFrame(id);
  }, []);

  const fetchDashboardSnapshot = useCallback(async () => {
    const [statsRes, pulseRes, attentionRes] = await Promise.allSettled([
      getInboxStats(),
      getDashboardPulse(),
      getDashboardAttention(),
    ]);
    return { statsRes, pulseRes, attentionRes };
  }, []);

  // A failed call keeps what is on screen: an unreachable API never reads as "nothing to do".
  const commitDashboardSnapshot = useCallback(
    (snap: Awaited<ReturnType<typeof fetchDashboardSnapshot>>) => {
      if (snap.statsRes.status === "fulfilled" && snap.statsRes.value) {
        setInboxStats(snap.statsRes.value);
      }
      if (snap.pulseRes.status === "fulfilled" && snap.pulseRes.value.isLive && snap.pulseRes.value.metrics) {
        setMetrics(snap.pulseRes.value.metrics);
      }
      if (snap.attentionRes.status === "fulfilled" && snap.attentionRes.value.isLive) {
        setAttentionItems(snap.attentionRes.value.items);
        setAttentionTotal(snap.attentionRes.value.total);
        setUrgentBrixx(snap.attentionRes.value.urgentExcludingRent);
      }
    },
    [setAttentionItems, setAttentionTotal, setInboxStats, setMetrics, setUrgentBrixx]
  );

  const refreshDashboard = useCallback(async () => {
    commitDashboardSnapshot(await fetchDashboardSnapshot());
  }, [commitDashboardSnapshot, fetchDashboardSnapshot]);

  // Loads at once, then keeps the counts current while the tab is open.
  usePolling(refreshDashboard, 30000);

  useEffect(() => {
    let mounted = true;
    const secondaryTimer = setTimeout(() => {
      if (!mounted) return;
      getPortfolio().then((res) => {
        if (mounted && res.ok) setPortfolio(res.data);
      });
    }, 160);

    return () => {
      mounted = false;
      clearTimeout(secondaryTimer);
    };
  }, [setPortfolio]);

  useEffect(() => {
    let mounted = true;
    getDashboardBriefing(briefingKind).then((res) => {
      if (mounted && res.isLive && res.data) {
        const data = res.data;
        setBriefings((prev) => ({ ...prev, [briefingKind]: data }));
      }
    });
    return () => {
      mounted = false;
    };
  }, [briefingKind, setBriefings]);

  // The server counts every thread, with the same rules as the inbox tabs. Until it has answered the counts are
  // unknown, never 0: a page that is still loading must not read "0 need your call".
  const countsKnown = inboxStats !== null;
  const currentNeedsYouCount = inboxStats?.needsYouCount ?? 0;
  const urgentMail = inboxStats?.urgentNeedsYouCount ?? 0;
  const urgentAttentionCount = urgentBrixx;
  const currentUrgentCount = urgentMail + urgentBrixx;
  // Urgent mail opens in the inbox; when the urgent items are all BRIXX ones they are on the maintenance page.
  const urgentHref = urgentMail > 0 ? "/inbox?tab=needs_you&urgency=urgent" : "/maintenance";

  // Portfolio footer stats
  // What is still owed on overdue BRIXX invoices, every month: the same figure and definition as Money
  // (the server computes it once; this page never adds up monthly rents itself).
  const overdueOwed = metrics?.overdueRentEur ?? 0;
  const portfolioUnits = useMemo(
    () => (portfolio ?? []).reduce((sum, c) => sum + c.totalUnits, 0),
    [portfolio]
  );
  const portfolioOccupied = useMemo(
    () => (portfolio ?? []).reduce((sum, c) => sum + c.occupiedUnits, 0),
    [portfolio]
  );
  const occupancyHeadline =
    portfolio && portfolioUnits > 0
      ? `${Math.round((portfolioOccupied / portfolioUnits) * 1000) / 10}%`
      : metrics && metrics.totalUnits > 0
        ? `${metrics.occupancyPercentage}%`
        : "—";

  const statLineItems: StatItem[] = useMemo(
    () => [
      {
        count: countsKnown ? currentNeedsYouCount : "…",
        label: t("emails need reply"),
        href: "/inbox?tab=needs_you",
      },
      {
        count: countsKnown ? currentUrgentCount : "…",
        label: t("urgent"),
        urgent: countsKnown && currentUrgentCount > 0,
        href: urgentHref,
      },
      {
        count: metrics ? metrics.autonomousActionsWeek : "…",
        label: t("sent this week"),
      },
    ],
    [countsKnown, currentNeedsYouCount, currentUrgentCount, urgentHref, metrics, t]
  );

  const handleSyncMailbox = async () => {
    setIsSyncing(true);
    try {
      const res = await syncGmailInbox();
      showToast(res.message);
      await refreshDashboard();
    } catch {
      showToast("Sync finished.");
    } finally {
      setIsSyncing(false);
    }
  };

  const firstName = user?.name?.trim().split(/\s+/)[0] ?? "";

  return (
    <WorkspaceShell
      pageTitle="Main Dashboard"
      pendingCount={inboxStats ? currentNeedsYouCount : undefined}
      onSyncMailbox={handleSyncMailbox}
      isSyncing={isSyncing}
      agentPageName="Today"
      agentContext={countsKnown ? `${currentNeedsYouCount} need you · ${currentUrgentCount} urgent` : undefined}
      onAgentAction={(actionType) => {
        if (actionType === "approve_queue_item") {
          router.push("/inbox");
        } else {
          showToast(`Action triggered: ${actionType}`);
        }
      }}
    >
      <main className="flex-1 w-full max-w-[920px] mx-auto px-4 sm:px-6 lg:px-8 pt-6 sm:pt-8 pb-24 md:pb-12 space-y-5 overflow-y-auto overflow-x-hidden min-w-0">
        {/* Top Greeting & Live Executive Briefing */}
        <header className="space-y-3">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
            <div>
              <p className="text-[12px] sm:text-[13px] font-medium text-[var(--ink-3)] tracking-tight">
                {clientDay ? `${clientDay} · Amsterdam (CET)` : "Amsterdam (CET)"}
              </p>
              <h1 className="font-heading font-bold text-[24px] sm:text-[30px] text-[var(--ink)] tracking-tight leading-tight mt-0.5">
                {briefingKind === "daily" ? "Hey" : "Weekly executive review"}
                {firstName ? `, ${firstName}` : ""}
              </h1>
            </div>

            <div className="inline-flex rounded-lg bg-[var(--selected)]/70 p-0.5 text-xs font-medium shrink-0 self-start sm:self-auto">
              <button
                type="button"
                onClick={() => setBriefingKind("daily")}
                className={cn(
                  "px-2.5 py-1 rounded-md transition-all cursor-pointer",
                  briefingKind === "daily"
                    ? "bg-white text-[var(--ink)] font-semibold shadow-2xs"
                    : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                )}
              >
                Daily pulse
              </button>
              <button
                type="button"
                onClick={() => setBriefingKind("weekly")}
                className={cn(
                  "px-2.5 py-1 rounded-md transition-all cursor-pointer",
                  briefingKind === "weekly"
                    ? "bg-white text-[var(--ink)] font-semibold shadow-2xs"
                    : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                )}
              >
                Weekly recap
              </button>
            </div>
          </div>

          {/* Live AI Briefing Sentence */}
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2.5">
            <p className="text-[13.5px] sm:text-[14.5px] text-[var(--ink-2)] leading-relaxed">
              <Sparkles className="w-3.5 h-3.5 text-[var(--accent)] inline-block mr-1.5 -mt-0.5" />
              {briefingData?.summarySentence ? (
                <span>{briefingData.summarySentence} </span>
              ) : (
                <span>Here is your live portfolio desk: </span>
              )}
              {countsKnown ? (
                <Link
                  href="/inbox?tab=needs_you"
                  className="font-semibold text-[var(--ink)] hover:underline underline-offset-4 whitespace-nowrap"
                >
                  {currentNeedsYouCount} emails need reply
                </Link>
              ) : (
                <span className="text-[var(--ink-3)] whitespace-nowrap">counting what needs your call…</span>
              )}
              {countsKnown && currentUrgentCount > 0 ? (
                <>
                  ,{" "}
                  <Link
                    href={urgentHref}
                    className="font-semibold text-[var(--accent-ink)] hover:underline underline-offset-4 whitespace-nowrap"
                  >
                    {currentUrgentCount} {currentUrgentCount === 1 ? "is" : "are"} urgent
                  </Link>
                </>
              ) : null}
              .
            </p>

            {briefingData?.sections && briefingData.sections.length > 0 && (
              <button
                type="button"
                onClick={() => setIsBriefingExpanded((prev) => !prev)}
                className="text-xs font-medium text-[var(--ink-2)] hover:text-[var(--ink)] inline-flex items-center gap-1 cursor-pointer shrink-0 self-start py-1 px-2 rounded-md hover:bg-[var(--selected)] transition-colors"
              >
                <span>{isBriefingExpanded ? "Hide breakdown" : "Breakdown"}</span>
                <ChevronDown
                  className={cn("w-3.5 h-3.5 transition-transform duration-150", isBriefingExpanded && "rotate-180")}
                />
              </button>
            )}
          </div>

          {isBriefingExpanded && briefingData && (
            <div className="p-4 sm:p-5 bg-white border border-[var(--line)]/70 rounded-xl shadow-2xs divide-y divide-[var(--line)]/50 text-xs space-y-3.5">
              {/* Executive Summary Memo */}
              {briefingData.executiveSummary && (
                <div className="pb-3.5 space-y-1">
                  <span className="font-semibold uppercase tracking-wider text-[10px] text-[var(--accent)] font-mono">
                    {briefingKind === "daily" ? "Morning Executive Memo" : "Weekly Executive Memo"}
                  </span>
                  <p className="text-[13px] text-[var(--ink)] leading-relaxed font-normal">
                    {briefingData.executiveSummary}
                  </p>
                </div>
              )}

              {/* Categorized grouping inside clean single surface */}
              {briefingData.sections && briefingData.sections.length > 0 && Array.from(new Set(briefingData.sections.map((s) => s.category))).map((catName) => {
                const groupSections = briefingData.sections.filter((s) => s.category === catName);
                return (
                  <div key={catName} className="py-3.5 first:pt-0 last:pb-0 space-y-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold uppercase tracking-wider text-[10px] text-[var(--ink-3)] font-mono">
                        {catName}
                      </span>
                      <span className="text-[10px] text-[var(--ink-3)]">·</span>
                      <span className="text-[10px] text-[var(--ink-3)]">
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
                                <span className="inline-block w-1.5 h-1.5 rounded-full bg-rose-500 shrink-0" />
                              )}
                              {sec.urgency === "high" && (
                                <span className="inline-block w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0" />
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
                              {sec.actionLabel || "Open"} →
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

          <StatLine items={statLineItems} className="pt-0.5" />
        </header>

        {/* M13 Live 6-Category Desk + All (BRIXX & Calendar) */}
        <CategoryDesk
          onAskAstra={(action) => {
            bindAskAstraContext(superAgent, action);
            superAgent.setIsOpen(true);
          }}
          allCount={attentionTotal}
          allHasUrgent={urgentAttentionCount > 0}
          allContent={
            <div className="space-y-5">
              <CalendarApprovalsCard
                onApproveSuccess={(_eventId, title) => {
                  showToast(`Visit approved & synced to Google Calendar: ${title}`);
                }}
                onInviteAnswered={(title, response) => {
                  showToast(`Invite ${response}: ${title}`);
                }}
              />

              <BrixxAttentionCard
                items={attentionItems}
                total={attentionTotal}
                urgentTotal={urgentAttentionCount}
                onlyUrgent={false}
              />
            </div>
          }
        />

        {/* Quiet Single-Line Portfolio Footer */}
        <footer className="border-t border-[var(--line)] pt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2 text-[12px] text-[var(--ink-3)]">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            {canAccess("money") && (
              <Link href="/money" className="hover:text-[var(--ink)] transition-colors">
                Overdue rent{" "}
                <span
                  className="font-mono font-medium text-[var(--ink-2)] tabular-nums"
                  title="Overdue BRIXX invoices, all months; bank settlement is in Exact Online"
                >
                  {metrics ? formatCurrency(overdueOwed) : "—"}
                </span>
                {metrics && metrics.overdueTenantsCount > 0 ? (
                  <span className="ml-1">({metrics.overdueTenantsCount} tenants)</span>
                ) : null}
              </Link>
            )}
            {canAccess("money") && canAccess("properties") && <span className="text-[var(--line)]">|</span>}
            {canAccess("properties") && (
              <Link href="/properties" className="hover:text-[var(--ink)] transition-colors">
                Occupancy{" "}
                <span className="font-mono font-medium text-[var(--ink-2)] tabular-nums">
                  {occupancyHeadline}
                </span>
                {portfolioUnits > 0 ? (
                  <span className="ml-1">
                    ({portfolioOccupied}/{portfolioUnits} units)
                  </span>
                ) : null}
              </Link>
            )}
          </div>

          <Link
            href="/inbox"
            className="inline-flex items-center gap-1 font-medium text-[var(--ink-2)] hover:text-[var(--ink)] whitespace-nowrap"
          >
            <span>Open full Inbox</span>
            <ArrowRight className="w-3 h-3" />
          </Link>
        </footer>
      </main>

      {toastMessage && (
        <div className="fixed bottom-[calc(4.5rem+env(safe-area-inset-bottom))] left-3.5 right-3.5 md:left-auto md:bottom-6 md:right-6 z-50 bg-[#0A0A0A] text-white text-[13px] font-semibold px-4 py-2.5 rounded-[12px] shadow-lg flex items-center gap-2.5 animate-in fade-in slide-in-from-bottom-2 duration-150">
          <Check className="w-4 h-4 text-[var(--accent)] shrink-0" />
          <span>{toastMessage}</span>
        </div>
      )}
    </WorkspaceShell>
  );
}
