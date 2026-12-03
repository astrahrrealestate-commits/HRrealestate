"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Clock, Inbox, Loader2, UserCheck } from "lucide-react";
import {
  chaseFollowup,
  getCategoryDesk,
  getDashboardCategories,
  resolveFollowup,
  type CategoryDeskData,
  type CategoryNextAction,
  type CategorySummaryItem,
} from "@/lib/api";
import {
  categoryLabel,
  extractPeriodYears,
  fallbackCategorySummaries,
  formatPeriodLabel,
  pickInitialCategory,
  type BusinessCategory,
  type DashboardTab,
  type UrgencyFilter,
} from "@/lib/categories";
import { CategoryTabs } from "@/components/today/CategoryTabs";
import { ThreadRow, type ThreadRowItem } from "@/components/ui/ThreadRow";
import { cn } from "@/lib/utils";
import { useCachedState } from "@/hooks/useCachedState";
import { usePolling } from "@/hooks/usePolling";
import { readView, writeView } from "@/lib/viewCache";
import { probeApiHealth } from "@/lib/backend";

function actionToThreadRow(action: CategoryNextAction): ThreadRowItem {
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

interface CategoryDeskViewProps {
  summaries: readonly CategorySummaryItem[];
  activeCategory: DashboardTab;
  desk: CategoryDeskData | null;
  loading?: boolean;
  loadingMore?: boolean;
  offline?: boolean;
  /** The last load of this view failed: never read as "nothing waiting". */
  failed?: boolean;
  urgencyFilter?: UrgencyFilter;
  onSelectUrgency?: (filter: UrgencyFilter) => void;
  sortOrder?: "priority" | "latest";
  onSelectSort?: (sort: "priority" | "latest") => void;
  periodFilter?: string;
  onSelectPeriod?: (period: string) => void;
  onLoadMore?: () => void;
  onLoadMoreRadar?: () => void;
  onSelectCategory: (category: DashboardTab) => void;
  onOpenAction?: (action: CategoryNextAction) => void;
  onAskAstra?: (action: CategoryNextAction) => void;
  onChaseFollowup?: (action: CategoryNextAction) => void;
  onResolveFollowup?: (action: CategoryNextAction) => void;
  allContent?: React.ReactNode;
  allCount?: number | null;
  allHasUrgent?: boolean;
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
  allContent,
  allCount = null,
  allHasUrgent = false,
}: CategoryDeskViewProps) {
  const showAllTab = Boolean(allContent);
  const isAllTab = activeCategory === "all";
  const label = isAllTab ? "All · BRIXX & Calendar" : (categoryLabel(activeCategory) ?? activeCategory);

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
  const availablePeriods = desk?.available_periods ?? [];
  const availableYears = useMemo(() => extractPeriodYears(availablePeriods), [availablePeriods]);

  const [showAllActions, setShowAllActions] = useState(false);
  const radarRef = React.useRef<HTMLDivElement>(null);

  const visibleActions = onLoadMore || showAllActions ? filteredActions : filteredActions.slice(0, 10);
  const hasServerMore = Boolean(onLoadMore && desk?.has_more);
  const totalLabel = desk?.total && desk.total > filteredActions.length ? `${filteredActions.length} of ${desk.total}` : `${filteredActions.length}`;
  const hasHiddenActions = !onLoadMore && filteredActions.length > 10;

  return (
    <section
      aria-label="Category desk"
      className="space-y-4 pt-1 min-w-0 max-w-full"
    >
      <CategoryTabs
        summaries={summaries}
        activeCategory={activeCategory}
        onSelect={onSelectCategory}
        showAllTab={showAllTab}
        allCount={allCount}
        allHasUrgent={allHasUrgent}
      />

      {isAllTab && allContent ? (
        <div className="space-y-4 pt-1">
          <p className="text-[13px] text-[var(--ink-2)]">
            <span className="font-semibold text-[var(--ink)]">{label}</span>
            <span> — Direct BRIXX tickets, rent/lease alerts, and Google Calendar visits (no mail or WhatsApp here).</span>
          </p>
          {allContent}
        </div>
      ) : (
        <>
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
                {/* Clean Urgency Filter Tabs */}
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

                {/* Minimalist Controls: Sort, Period & Commitments */}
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
            <div className="rounded-xl border border-[var(--line)]/70 overflow-hidden bg-white shadow-2xs divide-y divide-[var(--line)]/50">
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
            <div className="rounded-lg border border-dashed border-[var(--line)] bg-[var(--bg)]/50 px-4 py-5 text-center text-[12.5px] text-[var(--ink-3)]">
              {urgencyFilter === "all"
                ? `No open ${label.toLowerCase()} messages needing action right now.`
                : urgencyFilter === "low"
                  ? `No low-priority items in ${label}.`
                  : `No ${urgencyFilter === "emergency" ? "emergency" : "urgent"} items in ${label}.`}
            </div>
          ) : null}

          {!offline && (waitingForUs.length > 0 || waitingForOther.length > 0) && (
            <div ref={radarRef} className="pt-2 border-t border-[var(--line)] space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-[12px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                  Commitments &amp; Chasing Radar · {label}
                </h3>
                <span className="text-[11px] text-[var(--ink-3)] tabular-nums">
                  {waitingForUsTotal + waitingForOtherTotal} tracked
                </span>
              </div>

              <div className="space-y-3">
                {/* Subsection 1: Owed by Us (full width) */}
                <div className="rounded-xl border border-[var(--line)]/70 bg-white overflow-hidden shadow-2xs">
                  <div className="px-3.5 py-2 border-b border-[var(--line)]/50 bg-[var(--bg)]/30 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      <Inbox className="w-3.5 h-3.5 text-[var(--accent-ink)] shrink-0" />
                      <span className="text-[12.5px] font-semibold text-[var(--ink)] truncate">
                        Owed by Us
                      </span>
                    </div>
                    <span className="text-[11px] font-semibold tabular-nums text-[var(--ink-2)]">
                      {waitingForUs.length < waitingForUsTotal
                        ? `${waitingForUs.length} of ${waitingForUsTotal}`
                        : waitingForUsTotal}
                    </span>
                  </div>
                  {waitingForUs.length > 0 ? (
                    <div className="divide-y divide-[var(--line)]/50">
                      {waitingForUs.map((item) => {
                        const isDraftReady = Boolean(item.has_draft || item.approval_id !== null);
                        return (
                          <ThreadRow
                            key={item.id}
                            t={actionToThreadRow(item)}
                            actionLabel={isDraftReady ? "Review draft" : undefined}
                            onSelect={() => onOpenAction?.(item)}
                            onDone={onResolveFollowup ? () => onResolveFollowup(item) : undefined}
                            onAskAstra={onAskAstra ? () => onAskAstra(item) : undefined}
                          />
                        );
                      })}
                    </div>
                  ) : (
                    <p className="px-3.5 py-4 text-[12px] text-[var(--ink-3)]">
                      No overdue replies or open promises owed by us.
                    </p>
                  )}
                </div>

                {/* Subsection 2: Owed by Others (full width) */}
                <div className="rounded-xl border border-[var(--line)]/70 bg-white overflow-hidden shadow-2xs">
                  <div className="px-3.5 py-2 border-b border-[var(--line)]/50 bg-[var(--bg)]/30 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 min-w-0">
                      {waitingForOther.length > 0 ? (
                        <Clock className="w-3.5 h-3.5 text-[var(--ink-2)] shrink-0" />
                      ) : (
                        <UserCheck className="w-3.5 h-3.5 text-[var(--ink-3)] shrink-0" />
                      )}
                      <span className="text-[12.5px] font-semibold text-[var(--ink)] truncate">
                        Owed by Others
                      </span>
                    </div>
                    <span className="text-[11px] font-semibold tabular-nums text-[var(--ink-2)]">
                      {waitingForOther.length < waitingForOtherTotal
                        ? `${waitingForOther.length} of ${waitingForOtherTotal}`
                        : waitingForOtherTotal}
                    </span>
                  </div>
                  {waitingForOther.length > 0 ? (
                    <div className="divide-y divide-[var(--line)]/50">
                      {waitingForOther.map((item) => {
                        const hasDraft = Boolean(item.has_draft || item.approval_id !== null);
                        const canChase =
                          !hasDraft && ((item.overdue_days ?? 0) > 0 || item.wait_status === "escalated");
                        return (
                          <ThreadRow
                            key={item.id}
                            t={actionToThreadRow(item)}
                            actionLabel={
                              hasDraft ? ((item.chase_count ?? 0) > 0 ? "Review chaser" : "Review draft") : undefined
                            }
                            onSelect={() => onOpenAction?.(item)}
                            onChase={canChase && onChaseFollowup ? () => onChaseFollowup(item) : undefined}
                            onDone={onResolveFollowup ? () => onResolveFollowup(item) : undefined}
                            onAskAstra={onAskAstra ? () => onAskAstra(item) : undefined}
                          />
                        );
                      })}
                    </div>
                  ) : (
                    <p className="px-3.5 py-4 text-[12px] text-[var(--ink-3)]">
                      Nothing overdue or awaited from third parties in {label}.
                    </p>
                  )}
                </div>
                {hasMoreRadar && (
                  <button
                    type="button"
                    onClick={onLoadMoreRadar}
                    className="w-full py-2 text-center text-[12px] font-semibold text-[var(--accent-ink)] hover:bg-[var(--selected)] rounded-lg border border-[var(--line)] cursor-pointer transition-colors"
                  >
                    Load more commitments &amp; waits
                  </button>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}

interface CategoryDeskProps {
  onAskAstra?: (action: CategoryNextAction) => void;
  allContent?: React.ReactNode;
  allCount?: number | null;
  allHasUrgent?: boolean;
}

const PAGE_SIZE = 10;
const MORE_SIZE = 20;
const MAX_PAGE = 100; // the API's largest page
const RADAR_STEP = 25;
const RADAR_START = 15;
const REFRESH_MS = 30000;

interface LoadedDesk {
  key: string;
  category: DashboardTab;
  data: CategoryDeskData | null;
  failed?: boolean;
}

export function CategoryDesk({
  onAskAstra,
  allContent,
  allCount = null,
  allHasUrgent = false,
}: CategoryDeskProps) {
  const router = useRouter();
  const [summaries, setSummaries] = useCachedState<CategorySummaryItem[]>("today.categories", fallbackCategorySummaries());
  const [activeCategory, setActiveCategory] = useCachedState<DashboardTab>("today.category", "finance");
  const [urgencyFilter, setUrgencyFilter] = useState<UrgencyFilter>("all");
  const [sortOrder, setSortOrder] = useState<"priority" | "latest">("priority");
  const [periodFilter, setPeriodFilter] = useState<string>("all");
  const [radarLimit, setRadarLimit] = useState<number>(RADAR_START);
  const [loaded, setLoaded] = useState<LoadedDesk | null>(() => {
    const seen = readView<CategoryDeskData>(`today.desk.${activeCategory}`);
    return seen ? { key: "", category: activeCategory, data: seen } : null;
  });
  const [loadingMore, setLoadingMore] = useState<boolean>(false);
  const [offline, setOffline] = useState<boolean>(false);
  const [notice, setNotice] = useState<string | null>(null);
  // Whether he (or a previous visit) picked a tab; until then the most urgent category opens.
  const chosen = useRef(readView<DashboardTab>("today.category") !== undefined);
  const shownCount = useRef(PAGE_SIZE);
  // Only the newest desk request may write: a slower, older answer is dropped.
  const latestRequest = useRef(0);
  const refreshing = useRef<string | null>(null);
  const loadingMoreKey = useRef<string | null>(null);

  const queryKey = `${activeCategory}|${urgencyFilter}|${sortOrder}|${periodFilter}|${radarLimit}`;

  // Rows on screen always belong to the open tab; while another query loads, its own cached rows or nothing.
  const current = loaded && loaded.category === activeCategory ? loaded : null;
  const desk = current?.data ?? null;
  const failed = current?.key === queryKey && Boolean(current.failed);
  const loading = activeCategory !== "all" && !offline && loaded?.key !== queryKey;

  const options = useCallback(
    (limit: number, offset: number) => ({
      urgency: urgencyFilter,
      sort: sortOrder,
      period: periodFilter,
      limit,
      offset,
      radarLimit,
    }),
    [urgencyFilter, sortOrder, periodFilter, radarLimit]
  );

  const refreshSummaries = useCallback(async () => {
    const found = await getDashboardCategories();
    if (!found) {
      // A slow or failed summary call is not "offline": only an unreachable API is. Keep the tabs already shown.
      setOffline(!(await probeApiHealth()));
      return;
    }
    setOffline(false);
    setSummaries(found);
    if (!chosen.current) {
      chosen.current = true;
      setActiveCategory(pickInitialCategory(found));
    }
  }, [setActiveCategory, setSummaries]);

  /** `force` asks again even while the same query is in flight (after "Done", that answer is already old). */
  const refreshDesk = useCallback(
    async (force = false) => {
      const key = queryKey;
      if (activeCategory === "all" || loadingMoreKey.current === key) return;
      if (!force && refreshing.current === key) return;
      refreshing.current = key;
      const request = ++latestRequest.current;
      const limit = Math.min(MAX_PAGE, Math.max(PAGE_SIZE, shownCount.current));
      const data = await getCategoryDesk(activeCategory as BusinessCategory, options(limit, 0));
      if (request !== latestRequest.current) return;
      refreshing.current = null;
      if (!data) {
        // Keep what this very query already shows; never another tab's or filter's rows.
        setLoaded((prev) => ({
          key,
          category: activeCategory,
          data: prev?.category === activeCategory && prev.key === key ? prev.data : null,
          failed: true,
        }));
        return;
      }
      if (urgencyFilter === "all" && sortOrder === "priority" && periodFilter === "all" && radarLimit === RADAR_START) {
        writeView(`today.desk.${activeCategory}`, data);
      }
      setLoaded((prev) => {
        // Rows loaded beyond the API's largest page stay on screen below the refreshed ones.
        const tail = prev?.key === key ? (prev.data?.actions.slice(MAX_PAGE) ?? []) : [];
        const fresh = new Set(data.actions.map((a) => a.id));
        const actions = [...data.actions, ...tail.filter((a) => !fresh.has(a.id))];
        return { key, category: activeCategory, data: { ...data, actions } };
      });
    },
    [activeCategory, queryKey, options, urgencyFilter, sortOrder, periodFilter, radarLimit]
  );

  // For callbacks that outlive a tab or filter switch: always the query on screen now.
  const refreshCurrent = useRef(refreshDesk);
  useEffect(() => {
    refreshCurrent.current = refreshDesk;
  }, [refreshDesk]);

  useEffect(() => {
    shownCount.current = PAGE_SIZE;
  }, [activeCategory, urgencyFilter, sortOrder, periodFilter]);

  // New mail appears without a reload; the effect runs at once when the query changes.
  usePolling(refreshSummaries, REFRESH_MS);
  usePolling(() => refreshDesk(), REFRESH_MS);
  useEffect(() => {
    void refreshDesk();
  }, [refreshDesk]);

  const handleSelect = (category: DashboardTab) => {
    chosen.current = true;
    setNotice(null);
    if (category === activeCategory) return;
    setUrgencyFilter("all");
    setPeriodFilter("all");
    setRadarLimit(RADAR_START);
    const seen = readView<CategoryDeskData>(`today.desk.${category}`);
    setLoaded(seen ? { key: "", category, data: seen } : null);
    setActiveCategory(category);
  };

  const handleLoadMore = async () => {
    if (loadingMore || loading || activeCategory === "all" || !desk) return;
    setLoadingMore(true);
    const key = queryKey;
    loadingMoreKey.current = key;
    refreshing.current = null;
    const request = ++latestRequest.current; // a poll already in flight would cut the list back
    const data = await getCategoryDesk(activeCategory as BusinessCategory, options(MORE_SIZE, desk.actions.length));
    if (data && request === latestRequest.current) {
      const known = new Set(desk.actions.map((a) => a.id));
      const actions = [...desk.actions, ...data.actions.filter((a) => !known.has(a.id))];
      shownCount.current = actions.length;
      setLoaded({ key, category: activeCategory, data: { ...data, actions } });
    }
    loadingMoreKey.current = null;
    setLoadingMore(false);
  };

  const handleChaseFollowup = async (action: CategoryNextAction) => {
    if (!action.case_id) return;
    setNotice("Drafting the chaser…");
    const res = await chaseFollowup(action.case_id);
    if (res?.approval_id) {
      setNotice(null);
      router.push(action.target_url || "/inbox");
      return;
    }
    setNotice(
      res
        ? "No chaser was drafted: sending is paused for this company."
        : "Could not draft the chaser. Try again in a moment."
    );
  };

  const handleResolveFollowup = async (action: CategoryNextAction) => {
    if (!action.case_id) return;
    setNotice(null);
    const ok = await resolveFollowup(action.case_id);
    if (!ok) setNotice("Could not mark it done. Try again in a moment.");
    await Promise.all([refreshCurrent.current(true), refreshSummaries()]);
  };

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
        onLoadMore={handleLoadMore}
        onLoadMoreRadar={() => setRadarLimit((prev) => Math.min(200, prev + RADAR_STEP))}
        onSelectCategory={handleSelect}
        onOpenAction={(action) => router.push(action.target_url || "/inbox")}
        onAskAstra={onAskAstra}
        onChaseFollowup={handleChaseFollowup}
        onResolveFollowup={handleResolveFollowup}
        allContent={allContent}
        allCount={allCount}
        allHasUrgent={allHasUrgent}
      />
    </>
  );
}
