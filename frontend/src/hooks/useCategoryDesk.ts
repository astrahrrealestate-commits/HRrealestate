"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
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
  fallbackCategorySummaries,
  isBusinessCategory,
  normalizeCategoryTab,
  pickInitialCategory,
  type BusinessCategory,
  type UrgencyFilter,
} from "@/lib/categories";
import { useCachedState } from "@/hooks/useCachedState";
import { usePolling } from "@/hooks/usePolling";
import { readView, writeView } from "@/lib/viewCache";
import { probeApiHealth } from "@/lib/backend";

const PAGE_SIZE = 10;
const MORE_SIZE = 20;
const MAX_PAGE = 100;
const RADAR_STEP = 25;
const RADAR_START = 15;
const REFRESH_MS = 30000;

interface LoadedDesk {
  key: string;
  category: BusinessCategory;
  data: CategoryDeskData | null;
  failed?: boolean;
}

export function useCategoryDesk(externalUrgencyFilter?: UrgencyFilter) {
  const router = useRouter();
  const [summaries, setSummaries] = useCachedState<CategorySummaryItem[]>(
    "today.categories",
    fallbackCategorySummaries()
  );
  const [rawCategory, setActiveCategory] = useCachedState<BusinessCategory>("today.category", "finance");
  const activeCategory = normalizeCategoryTab(rawCategory, summaries);

  useEffect(() => {
    if (!isBusinessCategory(rawCategory)) {
      setActiveCategory(activeCategory);
    }
  }, [rawCategory, activeCategory, setActiveCategory]);

  const [urgencyFilter, setUrgencyFilter] = useState<UrgencyFilter>(externalUrgencyFilter ?? "all");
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

  const cachedChoice = readView<unknown>("today.category");
  const chosen = useRef(isBusinessCategory(cachedChoice));
  const shownCount = useRef(PAGE_SIZE);
  const latestRequest = useRef(0);
  const refreshing = useRef<string | null>(null);
  const loadingMoreKey = useRef<string | null>(null);

  const queryKey = `${activeCategory}|${urgencyFilter}|${sortOrder}|${periodFilter}|${radarLimit}`;

  const current = loaded && loaded.category === activeCategory ? loaded : null;
  const desk = current?.data ?? null;
  const failed = current?.key === queryKey && Boolean(current.failed);
  const loading = !offline && loaded?.key !== queryKey;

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

  const refreshDesk = useCallback(
    async (force = false) => {
      const key = queryKey;
      if (loadingMoreKey.current === key) return;
      if (!force && refreshing.current === key) return;
      refreshing.current = key;
      const request = ++latestRequest.current;
      const limit = Math.min(MAX_PAGE, Math.max(PAGE_SIZE, shownCount.current));
      const data = await getCategoryDesk(activeCategory, options(limit, 0));
      if (request !== latestRequest.current) return;
      refreshing.current = null;
      if (!data) {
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
        const tail = prev?.key === key ? (prev.data?.actions.slice(MAX_PAGE) ?? []) : [];
        const fresh = new Set(data.actions.map((a) => a.id));
        const actions = [...data.actions, ...tail.filter((a) => !fresh.has(a.id))];
        return { key, category: activeCategory, data: { ...data, actions } };
      });
    },
    [activeCategory, queryKey, options, urgencyFilter, sortOrder, periodFilter, radarLimit]
  );

  const refreshCurrent = useRef(refreshDesk);
  useEffect(() => {
    refreshCurrent.current = refreshDesk;
  }, [refreshDesk]);

  useEffect(() => {
    shownCount.current = PAGE_SIZE;
  }, [activeCategory, urgencyFilter, sortOrder, periodFilter]);

  usePolling(refreshSummaries, REFRESH_MS);
  usePolling(() => refreshDesk(), REFRESH_MS);
  useEffect(() => {
    void refreshDesk();
  }, [refreshDesk]);

  const selectCategory = useCallback(
    (category: BusinessCategory) => {
      chosen.current = true;
      setNotice(null);
      if (category === activeCategory) return;
      setUrgencyFilter("all");
      setPeriodFilter("all");
      setRadarLimit(RADAR_START);
      const seen = readView<CategoryDeskData>(`today.desk.${category}`);
      setLoaded(seen ? { key: "", category, data: seen } : null);
      setActiveCategory(category);
    },
    [activeCategory, setActiveCategory]
  );

  const loadMore = useCallback(async () => {
    if (loadingMore || loading || !desk) return;
    setLoadingMore(true);
    const key = queryKey;
    loadingMoreKey.current = key;
    refreshing.current = null;
    const request = ++latestRequest.current;
    const data = await getCategoryDesk(activeCategory, options(MORE_SIZE, desk.actions.length));
    if (data && request === latestRequest.current) {
      const known = new Set(desk.actions.map((a) => a.id));
      const actions = [...desk.actions, ...data.actions.filter((a) => !known.has(a.id))];
      shownCount.current = actions.length;
      setLoaded({ key, category: activeCategory, data: { ...data, actions } });
    }
    loadingMoreKey.current = null;
    setLoadingMore(false);
  }, [loadingMore, loading, activeCategory, desk, queryKey, options]);

  const handleChaseFollowup = useCallback(
    async (action: CategoryNextAction) => {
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
    },
    [router]
  );

  const handleResolveFollowup = useCallback(
    async (action: CategoryNextAction) => {
      if (!action.case_id) return;
      setNotice(null);
      const ok = await resolveFollowup(action.case_id);
      if (!ok) setNotice("Could not mark it done. Try again in a moment.");
      await Promise.all([refreshCurrent.current(true), refreshSummaries()]);
    },
    [refreshSummaries]
  );

  const loadMoreRadar = useCallback(() => {
    setRadarLimit((prev) => Math.min(200, prev + RADAR_STEP));
  }, []);

  const openAction = useCallback(
    (action: CategoryNextAction) => {
      router.push(action.target_url || "/inbox");
    },
    [router]
  );

  return {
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
  };
}
