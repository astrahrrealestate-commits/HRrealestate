"use client";

import React, { useMemo, useState } from "react";
import Link from "next/link";
import { Clock, Loader2 } from "lucide-react";
import type { CategoryDeskData, CategoryNextAction, CategorySummaryItem } from "@/lib/api";
import {
  categoryLabel,
  extractPeriodYears,
  formatPeriodLabel,
  type BusinessCategory,
  type UrgencyFilter,
} from "@/lib/categories";
import { CategoryTabs } from "@/components/today/CategoryTabs";
import { CommitmentsRadarPanel } from "@/components/today/CommitmentsRadarPanel";
import { ThreadRow, type ThreadRowItem } from "@/components/ui/ThreadRow";
import { useCategoryDesk } from "@/hooks/useCategoryDesk";
import { useLanguage } from "@/context/LanguageContext";
import { cn } from "@/lib/utils";

export function actionToThreadRow(action: CategoryNextAction): ThreadRowItem {
  const isDraftReady = Boolean(action.has_draft || action.kind === "approve_draft" || action.approval_id !== null);
  const contactName = action.sender_name || action.title;
  const subjectText = action.sender_name
    ? action.subject || (action.title !== action.sender_name ? action.title : action.why)
    : action.why;
  const snippetText =
    action.obligation ||
    action.prepared ||
    (action.sender_name && action.why !== subjectText ? action.why : "");

  return {
    id: action.id,
    contactName,
    channel: action.channel ?? undefined,
    unit: action.unit_label || "",
    subject: subjectText || action.title,
    snippet: snippetText,
    hasDraft: isDraftReady,
    lastFromUs: action.waiting_side === "third_party",
    lastAt: action.last_at || action.due_at || "",
    urgent: action.urgency === "high",
    urgency: action.urgency,
    waitingDays: action.waiting_days ?? undefined,
    overdueDays: action.overdue_days ?? 0,
    chaseCount: action.chase_count ?? 0,
    chaseLimit: action.chase_limit,
    waitStatus: action.wait_status ?? undefined,
    dueAt: action.due_at,
    isRead: action.is_read ?? true,
    category: action.category,
    status: action.waiting_side === "third_party" ? "waiting" : "needs_you",
  };
}

export interface CategoryDeskViewProps {
  summaries: readonly CategorySummaryItem[];
  activeCategory: BusinessCategory;
  desk: CategoryDeskData | null;
  loading?: boolean;
  loadingMore?: boolean;
  offline?: boolean;
  failed?: boolean;
  urgencyFilter?: UrgencyFilter;
  onSelectUrgency?: (filter: UrgencyFilter) => void;
  sortOrder?: "priority" | "latest";
  onSelectSort?: (sort: "priority" | "latest") => void;
  periodFilter?: string;
  onSelectPeriod?: (period: string) => void;
  onLoadMore?: () => void;
  onLoadMoreRadar?: () => void;
  onSelectCategory: (category: BusinessCategory) => void;
  onOpenAction?: (action: CategoryNextAction) => void;
  onAskAstra?: (action: CategoryNextAction) => void;
  onChaseFollowup?: (action: CategoryNextAction) => void;
  onResolveFollowup?: (action: CategoryNextAction) => void;
}

export function CategoryDeskView({
  summaries,
  activeCategory,
  desk,
  loading = false,
  loadingMore = false,
  offline = false,
  failed = false,
  urgencyFilter = "all",
  onSelectUrgency,
  sortOrder = "priority",
  onSelectSort,
  periodFilter = "all",
  onSelectPeriod,
  onLoadMore,
  onLoadMoreRadar,
  onSelectCategory,
  onOpenAction,
  onAskAstra,
  onChaseFollowup,
  onResolveFollowup,
}: CategoryDeskViewProps) {
  const { language } = useLanguage();
  const lang = language === "nl" ? "nl" : "en";
  const label = categoryLabel(activeCategory, lang) ?? activeCategory;

  const allActions = useMemo(() => desk?.actions ?? [], [desk?.actions]);
  const emergencyCount = useMemo(
    () => desk?.emergency_count ?? allActions.filter((a) => a.urgency === "emergency").length,
    [desk?.emergency_count, allActions]
  );
  const urgentCount = useMemo(
    () => desk?.urgent_count ?? allActions.filter((a) => a.urgency === "high").length,
    [desk?.urgent_count, allActions]
  );
  const lowCount = useMemo(
    () =>
      desk?.low_count ??
      allActions.filter((a) => a.urgency === "normal" || a.urgency === "low").length,
    [desk?.low_count, allActions]
  );
  const filteredActions = useMemo(() => {
    if (urgencyFilter === "emergency") return allActions.filter((a) => a.urgency === "emergency");
    if (urgencyFilter === "high") return allActions.filter((a) => a.urgency === "high");
    if (urgencyFilter === "low") {
      return allActions.filter((a) => a.urgency === "normal" || a.urgency === "low");
    }
    return allActions;
  }, [allActions, urgencyFilter]);

  const waitingForUs = desk?.waiting_for_us ?? [];
  const waitingForOther = desk?.waiting_for_other ?? [];
  const waitingForUsTotal = desk?.waiting_for_us_total ?? waitingForUs.length;
  const waitingForOtherTotal = desk?.waiting_for_other_total ?? waitingForOther.length;
  const hasMoreRadar =
    Boolean(onLoadMoreRadar) &&
    (waitingForUs.length < waitingForUsTotal || waitingForOther.length < waitingForOtherTotal);
  const availablePeriods = useMemo(() => desk?.available_periods ?? [], [desk?.available_periods]);
  const availableYears = useMemo(() => extractPeriodYears(availablePeriods), [availablePeriods]);

  const [showAllActions, setShowAllActions] = useState(false);
  const radarRef = React.useRef<HTMLDivElement>(null);

  const visibleActions = onLoadMore || showAllActions ? filteredActions : filteredActions.slice(0, 10);
  const hasServerMore = Boolean(onLoadMore && desk?.has_more);
  const totalLabel =
    desk?.total && desk.total > filteredActions.length
      ? `${filteredActions.length} of ${desk.total}`
      : `${filteredActions.length}`;
  const hasHiddenActions = !onLoadMore && filteredActions.length > 10;

  return (
    <section aria-label="Category desk" className="space-y-4 min-w-0 max-w-full">
      <CategoryTabs summaries={summaries} activeCategory={activeCategory} onSelect={onSelectCategory} />

      <div className="space-y-2 pt-0.5">
        <div className="flex items-center gap-2 min-w-0">
          <p className="text-[13px] text-[var(--ink-2)] leading-snug">
            <span className="font-semibold text-[var(--ink)]">{label}</span>
            {offline ? (
              <span> — Offline. Connect to load open actions.</span>
            ) : failed ? (
              <span> — Could not load. Retrying…</span>
            ) : desk?.brief ? (
              <span> — &ldquo;{desk.brief}&rdquo;</span>
            ) : loading ? (
              <span> — Loading actions…</span>
            ) : (
              <span> — Quiet. Nothing waiting right now.</span>
            )}
          </p>
          {loading && <Loader2 className="w-3.5 h-3.5 animate-spin text-[var(--ink-3)] shrink-0" />}
        </div>

        {!offline && (
          <div className="flex flex-wrap items-center justify-between gap-y-2 gap-x-3 pt-1">
            {onSelectUrgency && (
              <div
                role="group"
                aria-label="Urgency filter"
                className="inline-flex flex-wrap items-center gap-1 max-w-full"
              >
                {(
                  [
                    {
                      id: "all",
                      text: "All",
                      count:
                        urgencyFilter === "all"
                          ? (desk?.total ?? allActions.length)
                          : emergencyCount + urgentCount + lowCount,
                    },
                    { id: "emergency", text: "Emergency", count: emergencyCount },
                    { id: "high", text: "Urgent", count: urgentCount },
                    { id: "low", text: "Low", count: lowCount },
                  ] as const
                ).map((opt) => {
                  const selected = urgencyFilter === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => onSelectUrgency(opt.id)}
                      className={cn(
                        "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-[12px] transition-all cursor-pointer whitespace-nowrap",
                        selected
                          ? "bg-[var(--ink)] text-white font-semibold shadow-2xs"
                          : "text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)] font-medium"
                      )}
                    >
                      <span>{opt.text}</span>
                      {opt.count > 0 && (
                        <span
                          className={cn(
                            "tabular-nums text-[10.5px]",
                            selected
                              ? "text-white/85"
                              : opt.id === "emergency"
                                ? "text-[#E14D12] font-semibold"
                                : "text-[var(--ink-3)] font-medium"
                          )}
                        >
                          {opt.count}
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-2 text-xs max-w-full">
              {onSelectSort && (
                <div
                  role="group"
                  aria-label="Sort order"
                  className="inline-flex items-center gap-0.5 bg-[var(--selected)]/60 rounded-md p-0.5"
                >
                  {(
                    [
                      { id: "priority", text: "Urgent + Latest" },
                      { id: "latest", text: "Latest" },
                    ] as const
                  ).map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => onSelectSort(s.id)}
                      className={cn(
                        "px-2 py-0.5 rounded text-[11px] transition-all cursor-pointer whitespace-nowrap",
                        sortOrder === s.id
                          ? "bg-white text-[var(--ink)] font-semibold shadow-2xs"
                          : "text-[var(--ink-3)] hover:text-[var(--ink)] font-medium"
                      )}
                    >
                      {s.text}
                    </button>
                  ))}
                </div>
              )}

              {onSelectPeriod && (availablePeriods.length > 0 || periodFilter !== "all") && (
                <select
                  aria-label="Filter by period"
                  value={periodFilter}
                  onChange={(e) => onSelectPeriod(e.target.value)}
                  className="bg-transparent text-[11px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] py-1 px-1.5 rounded-md hover:bg-[var(--selected)] cursor-pointer focus:outline-none border-0"
                >
                  <option value="all">All time</option>
                  <option value="this_week">This week</option>
                  {availablePeriods.map((p) => (
                    <option key={p} value={p}>
                      {formatPeriodLabel(p)}
                    </option>
                  ))}
                  {availableYears.map((y) => (
                    <option key={y} value={y}>
                      Year {y}
                    </option>
                  ))}
                </select>
              )}

              {(waitingForUsTotal > 0 || waitingForOtherTotal > 0) && (
                <button
                  type="button"
                  onClick={() => radarRef.current?.scrollIntoView({ behavior: "smooth", block: "start" })}
                  className="inline-flex items-center gap-1.5 py-1 px-2 rounded-md hover:bg-[var(--selected)] text-[11.5px] font-medium text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer whitespace-nowrap transition-colors"
                  title="Jump to commitments & chasing radar"
                >
                  <Clock className="w-3 h-3 text-[var(--accent-ink)]" />
                  <span>
                    {waitingForUsTotal} Owed by Us · {waitingForOtherTotal} Owed by Others
                  </span>
                </button>
              )}
            </div>
          </div>
        )}
      </div>

      {!offline && filteredActions.length > 0 ? (
        <div className="rounded-xl border border-[var(--line)] overflow-hidden bg-white divide-y divide-[var(--line)]/50">
          {visibleActions.map((action) => {
            const isDraftReady = Boolean(
              action.has_draft || action.kind === "approve_draft" || action.approval_id !== null
            );
            return (
              <div key={action.id}>
                <ThreadRow
                  t={actionToThreadRow(action)}
                  actionLabel={isDraftReady ? "Review draft" : "Open"}
                  onSelect={() => onOpenAction?.(action)}
                  onAskAstra={onAskAstra ? () => onAskAstra(action) : undefined}
                />
                <div className="sr-only">
                  <span>{action.title}</span>
                  <span>{action.why}</span>
                  {action.prepared && <span>{action.prepared}</span>}
                  <Link href={action.target_url || "/inbox"}>
                    {isDraftReady ? "Review draft" : "Open"}
                  </Link>
                </div>
              </div>
            );
          })}
          {hasServerMore ? (
            <button
              type="button"
              onClick={onLoadMore}
              disabled={loadingMore}
              className="w-full py-2.5 text-center text-[12px] font-semibold text-[var(--accent-ink)] hover:bg-[var(--selected)] border-t border-[var(--line)] cursor-pointer transition-colors disabled:opacity-50"
            >
              {loadingMore ? "Loading more…" : `Load more (${totalLabel} shown)`}
            </button>
          ) : hasHiddenActions ? (
            <button
              type="button"
              onClick={() => setShowAllActions((prev) => !prev)}
              className="w-full py-2.5 text-center text-[12px] font-semibold text-[var(--accent-ink)] hover:bg-[var(--selected)] border-t border-[var(--line)] cursor-pointer transition-colors"
            >
              {showAllActions ? "Show fewer" : `Show all ${filteredActions.length} items`}
            </button>
          ) : null}
        </div>
      ) : !offline && !loading && !failed ? (
        <div className="rounded-xl border border-dashed border-[var(--line)] bg-[var(--bg)]/50 px-4 py-5 text-center text-[12.5px] text-[var(--ink-3)]">
          {urgencyFilter === "all"
            ? `No open ${label.toLowerCase()} messages needing action right now.`
            : urgencyFilter === "low"
              ? `No low-priority items in ${label}.`
              : `No ${urgencyFilter === "emergency" ? "emergency" : "urgent"} items in ${label}.`}
        </div>
      ) : null}

      {!offline && (
        <CommitmentsRadarPanel
          label={label}
          waitingForUs={waitingForUs}
          waitingForOther={waitingForOther}
          waitingForUsTotal={waitingForUsTotal}
          waitingForOtherTotal={waitingForOtherTotal}
          hasMoreRadar={hasMoreRadar}
          actionToThreadRow={actionToThreadRow}
          onOpenAction={onOpenAction}
          onAskAstra={onAskAstra}
          onChaseFollowup={onChaseFollowup}
          onResolveFollowup={onResolveFollowup}
          onLoadMoreRadar={onLoadMoreRadar}
          radarRef={radarRef}
        />
      )}
    </section>
  );
}

interface CategoryDeskProps {
  onAskAstra?: (action: CategoryNextAction) => void;
}

export function CategoryDesk({ onAskAstra }: CategoryDeskProps) {
  const {
    summaries,
    activeCategory,
    desk,
    loading,
    loadingMore,
    offline,
    failed,
    notice,
    urgencyFilter,
    setUrgencyFilter,
    sortOrder,
    setSortOrder,
    periodFilter,
    setPeriodFilter,
    selectCategory,
    loadMore,
    loadMoreRadar,
    openAction,
    handleChaseFollowup,
    handleResolveFollowup,
  } = useCategoryDesk();

  return (
    <>
      {notice && (
        <p role="status" className="text-[12.5px] text-[var(--ink-2)]">
          {notice}
        </p>
      )}
      <CategoryDeskView
        summaries={summaries}
        activeCategory={activeCategory}
        desk={desk}
        loading={loading}
        loadingMore={loadingMore}
        offline={offline}
        failed={failed}
        urgencyFilter={urgencyFilter}
        onSelectUrgency={setUrgencyFilter}
        sortOrder={sortOrder}
        onSelectSort={setSortOrder}
        periodFilter={periodFilter}
        onSelectPeriod={setPeriodFilter}
        onLoadMore={loadMore}
        onLoadMoreRadar={loadMoreRadar}
        onSelectCategory={selectCategory}
        onOpenAction={openAction}
        onAskAstra={onAskAstra}
        onChaseFollowup={handleChaseFollowup}
        onResolveFollowup={handleResolveFollowup}
      />
    </>
  );
}
