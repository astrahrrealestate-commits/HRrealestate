"use client";

import { sendOutcome } from "@/lib/delivery";
import { reopenMessage } from "@/lib/reopen";
import type { SendRecipients } from "@/lib/emailRecipients";
import { approveOrReply } from "@/lib/approveDraft";
import { bindThreadContext } from "@/lib/inboxPageContext";
import React, { useState, useMemo, useEffect, useCallback, useRef, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { FilterBar, FilterTab, FilterGroup, SortChoice } from "@/components/ui/FilterBar";
import { ResizeHandle, usePersistedPaneSize } from "@/components/ui/ResizableSplit";
import { InboxThreadList } from "@/components/inbox/InboxThreadList";
import { InboxConversationView } from "@/components/inbox/InboxConversationView";
import { useCompose } from "@/context/ComposeContext";
import { ShortcutHelp } from "@/components/inbox/ShortcutHelp";
import { inboxShortcut, parseInboxSearch, REPLY_SHORTCUT_EVENT } from "@/lib/inboxSearch";
import { formatClock } from "@/lib/clock";
import { matchesFilters, matchesTab, isActivelySnoozed } from "@/lib/inboxFilters";
import { facetCount, filterParams, urlFilterIds, type Facets } from "@/lib/inboxQuery";
import { InboxThread } from "@/types/inbox";
import { Check, Clock, Columns2, Rows2, List, PenSquare, MailOpen } from "lucide-react";
import {
  approveInboxDraft,
  sendThreadReply,
  getInboxThreads,
  syncGmailInbox,
  markThreadRead,
  markThreadDone,
  reopenThread,
  snoozeThread,
} from "@/lib/api";
import { isUrgent } from "@/lib/selectors";
import { fetchInboxThreadById } from "@/lib/inboxSingleThread";
import { cn } from "@/lib/utils";
import { useSuperAgent } from "@/context/SuperAgentContext";
import { useLanguage } from "@/context/LanguageContext";
import { SHOWN_CATEGORIES, categoryLabel } from "@/lib/categoryLabels";
import { extractPeriodYears, formatPeriodLabel } from "@/lib/categories";
import { usePolling } from "@/hooks/usePolling";
import { useCachedState } from "@/hooks/useCachedState";
import { readView } from "@/lib/viewCache";
import { mergeFirstPage } from "@/lib/inboxMerge";

type InboxLayoutMode = "vertical" | "horizontal" | "list";

function findMatchingThread(allThreads: InboxThread[], query: string): InboxThread | null {
  if (!query) return null;
  const qClean = query.replace(/^(case-|thread-|#)/, "").trim().toLowerCase();
  if (!qClean) return null;

  const exact = allThreads.find(
    (t) =>
      t.id.toLowerCase() === query.toLowerCase() ||
      t.id.toLowerCase() === qClean ||
      (t.caseRef && t.caseRef.toLowerCase() === query.toLowerCase()) ||
      (t.caseRef && t.caseRef.replace(/^#/, "").toLowerCase() === qClean) ||
      (t.approvalId && t.approvalId.toLowerCase() === query.toLowerCase())
  );
  if (exact) return exact;

  const partial = allThreads.find(
    (t) =>
      t.id.toLowerCase().includes(qClean) ||
      qClean.includes(t.id.toLowerCase()) ||
      (t.caseRef && t.caseRef.toLowerCase().includes(qClean)) ||
      (t.approvalId && t.approvalId.toLowerCase().includes(qClean))
  );
  if (partial) return partial;

  if (qClean.length >= 3) {
    const byText = allThreads.find(
      (t) =>
        t.senderName.toLowerCase().includes(qClean) ||
        t.unitLabel.toLowerCase().includes(qClean)
    );
    if (byText) return byText;
  }

  return null;
}

function InboxContent() {
  const router = useRouter();
  const { t } = useLanguage();
  const searchParams = useSearchParams();
  const superAgent = useSuperAgent();

  const [threads, setThreads] = useCachedState<InboxThread[]>("inbox.threads", []);
  const [totalServerThreads, setTotalServerThreads] = useCachedState<number>("inbox.total", 0);
  const [availablePeriods, setAvailablePeriods] = useCachedState<string[]>("inbox.periods", []);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "error">(() =>
    readView("inbox.threads") === undefined ? "loading" : "ready"
  );
  const [facets, setFacets] = useCachedState<Facets>("inbox.facets", {});
  const [tabCounts, setTabCounts] = useCachedState<Record<string, number>>("inbox.tabCounts", {});
  const [hasMore, setHasMore] = useCachedState<boolean>("inbox.hasMore", true);
  const [isLoadingMore, setIsLoadingMore] = useState<boolean>(false);

  const threadParam = searchParams?.get("thread") || "";
  const draftParam = searchParams?.get("draft") || "";
  const searchParam = searchParams?.get("search") || "";
  const tabParam = searchParams?.get("tab") || "";
  const urgencyParam = searchParams?.get("urgency") || "";
  const categoryParam = searchParams?.get("category") || "";

  const [activeTab, setActiveTab] = useState<string>(() =>
    ["needs_you", "unread", "snoozed", "all", "done"].includes(tabParam) ? tabParam : "all"
  );
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedFilterIds, setSelectedFilterIds] = useState<string[]>(() =>
    urlFilterIds(urgencyParam, categoryParam)
  );
  const [sortBy, setSortBy] = useState<string>("latest");
  const [checkedIds, setCheckedIds] = useState<Set<string>>(new Set());
  const [toast, setToast] = useState<{ message: string; actionLabel?: string; onAction?: () => void } | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [isSyncing, setIsSyncing] = useState<boolean>(false);
  const { openCompose } = useCompose();
  const [isShortcutHelpOpen, setIsShortcutHelpOpen] = useState(false);
  const [showThreadsDrawer, setShowThreadsDrawer] = useState<boolean>(false);
  const [isMobile, setIsMobile] = useState<boolean>(false);
  const [layoutMode, setLayoutMode] = useState<InboxLayoutMode>("vertical");

  useEffect(() => {
    if (["needs_you", "unread", "snoozed", "all", "done"].includes(tabParam)) {
      setActiveTab(tabParam);
    }
  }, [tabParam]);

  useEffect(() => {
    if (urgencyParam || categoryParam) {
      setSelectedFilterIds(urlFilterIds(urgencyParam, categoryParam));
    }
  }, [urgencyParam, categoryParam]);

  const {
    size: listWidth,
    applyDelta: resizeListWidth,
    commitSize: commitListWidth,
    resetSize: resetListWidth,
  } = usePersistedPaneSize("estateos_inbox_list_w", 340, 250, 560);

  const {
    size: listHeight,
    applyDelta: resizeListHeight,
    commitSize: commitListHeight,
    resetSize: resetListHeight,
  } = usePersistedPaneSize("estateos_inbox_list_h", 260, 150, 480);

  useEffect(() => {
    try {
      const saved = localStorage.getItem("estateos_inbox_layout") as InboxLayoutMode | null;
      if (saved === "vertical" || saved === "horizontal" || saved === "list") {
        setLayoutMode(saved);
      }
    } catch {}
  }, []);

  const cycleLayoutMode = () => {
    const order: InboxLayoutMode[] = ["vertical", "horizontal", "list"];
    const next = order[(order.indexOf(layoutMode) + 1) % order.length];
    setLayoutMode(next);
    setShowThreadsDrawer(false);
    try {
      localStorage.setItem("estateos_inbox_layout", next);
    } catch {}
  };

  useEffect(() => {
    if (searchParam) {
      setSearchQuery(searchParam);
      setActiveTab("all");
    }
  }, [searchParam]);

  const [selectedThreadId, setSelectedThreadId] = useState<string>(threadParam);

  useEffect(() => {
    const handleResize = () => {
      setIsMobile(window.innerWidth < 1024);
    };
    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  const deepLinkedRef = useRef<string>("");
  const fetchedByIdRef = useRef(new Set<string>());
  const localSelectRef = useRef<string>("");

  useEffect(() => {
    if (threadParam) {
      const matched = findMatchingThread(threads, threadParam);
      if (matched) {
        setSelectedThreadId(matched.id);
        const isLocalSelection = localSelectRef.current === matched.id;
        if (!isLocalSelection && !matchesTab(matched, activeTab)) {
          setActiveTab("all");
        }
      } else {
        setSelectedThreadId(threadParam);
        if (loadState === "ready" && deepLinkedRef.current !== threadParam) {
          deepLinkedRef.current = threadParam;
          void fetchInboxThreadById(threadParam).then((fetched) => {
            if (!mountedRef.current || !fetched) return;
            fetchedByIdRef.current.add(fetched.id);
            setThreads((prev) => (findMatchingThread(prev, fetched.id) ? prev : [fetched, ...prev]));
            setSelectedThreadId(fetched.id);
            if (!matchesTab(fetched, activeTab)) {
              setActiveTab("all");
            }
          });
        }
      }
    } else {
      deepLinkedRef.current = "";
      localSelectRef.current = "";
      setSelectedThreadId("");
    }
  }, [threadParam, threads, loadState, setThreads, activeTab]);

  useEffect(() => {
    const handleCustomNav = (e: Event) => {
      const customEvent = e as CustomEvent<{ url: string }>;
      const url = customEvent?.detail?.url;
      if (url && url.includes("/inbox")) {
        const match = url.match(/[?&]thread=([^&]+)/);
        if (match) {
          const target = decodeURIComponent(match[1]);
          const matched = findMatchingThread(threads, target);
          if (matched) {
            setSelectedThreadId(matched.id);
            if (!matchesTab(matched, activeTab)) {
              setActiveTab("all");
            }
          } else {
            setSelectedThreadId(target);
          }
        }
      }
    };
    window.addEventListener("estateos:navigate", handleCustomNav);
    return () => window.removeEventListener("estateos:navigate", handleCustomNav);
  }, [threads, activeTab]);

  const threadParamRef = useRef(threadParam);
  useEffect(() => {
    threadParamRef.current = threadParam;
  }, [threadParam]);

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // False until this visit's own fetch has answered: until then the rows are last visit's, so nothing is decided
  // on them, and older pages kept from last visit are dropped rather than shown as current.
  const freshRef = useRef(false);
  useEffect(
    () => () => {
      freshRef.current = false;
      fetchedByIdRef.current = new Set();
      deepLinkedRef.current = "";
    },
    []
  );
  const notYetFresh = () => {
    if (freshRef.current) return false;
    showToast("Still refreshing this thread. Try again in a moment.");
    return true;
  };

  // Gmail-style operators in the search box (from:tenants, in:gmail, is:unread …) become ticks and a tab.
  const parsedSearch = useMemo(() => parseInboxSearch(searchQuery), [searchQuery]);
  const effectiveFilterIds = useMemo(
    () => (parsedSearch.filterIds.length ? [...new Set([...selectedFilterIds, ...parsedSearch.filterIds])] : selectedFilterIds),
    [selectedFilterIds, parsedSearch.filterIds]
  );
  const effectiveTab = parsedSearch.tab ?? activeTab;
  const filters = useMemo(() => filterParams(effectiveFilterIds), [effectiveFilterIds]);

  const apiSort = useMemo<"recent" | "oldest" | "priority">(() => {
    if (sortBy === "urgency") return "priority";
    if (sortBy === "oldest") return "oldest";
    return "recent";
  }, [sortBy]);

  const query = useMemo(
    () => ({ ...filters, tab: effectiveTab, search: parsedSearch.text, sort: apiSort }),
    [filters, effectiveTab, parsedSearch.text, apiSort]
  );
  const queryKey = JSON.stringify(query);
  // The query on screen: an answer to any other one (a filter changed while it was in flight) is dropped.
  const queryKeyRef = useRef(queryKey);
  const inFlightRef = useRef(new Set<string>());
  useEffect(() => {
    if (queryKeyRef.current === queryKey) return;
    queryKeyRef.current = queryKey;
    freshRef.current = false; // rows loaded for the previous filters do not carry over
  }, [queryKey]);

  const fetchThreads = useCallback(() => {
    const key = JSON.stringify(query);
    if (inFlightRef.current.has(key)) return;
    inFlightRef.current.add(key);
    getInboxThreads({ ...query, limit: 20, offset: 0 })
      .then((res) => {
        if (!mountedRef.current || queryKeyRef.current !== key) return;
        if (!res.isLive) {
          setLoadState((prev) => (prev === "ready" ? prev : "error"));
          return;
        }
        const { threads: live, total, hasMore: more } = res;
        setLoadState("ready");
        if (total !== undefined) setTotalServerThreads(total);
        if (res.availablePeriods) setAvailablePeriods(res.availablePeriods);
        setFacets(res.facets ?? {});
        setTabCounts(res.tabCounts ?? {});

        const firstOfVisit = !freshRef.current;
        freshRef.current = true;
        // A poll refreshes page one only: after "load more" the server's flag for page one would be wrong.
        setThreads((prev) => {
          if (more !== undefined && (firstOfVisit || prev.length <= 20)) setHasMore(more);
          const currentParam = threadParamRef.current;
          return mergeFirstPage(prev, live, {
            firstOfVisit,
            matches: (t) => Boolean(currentParam && findMatchingThread([t], currentParam)),
            fetchedThisVisit: fetchedByIdRef.current,
          });
        });

        const currentParam = threadParamRef.current;
        if (live.length > 0 && currentParam) {
          const m = findMatchingThread(live, currentParam);
          if (m) setSelectedThreadId(m.id);
        } else if (live.length === 0 && !currentParam) {
          setSelectedThreadId("");
        }
      })
      .catch((err) => {
        console.warn("Failed to load live inbox threads:", err);
        if (mountedRef.current) setLoadState((prev) => (prev === "ready" ? prev : "error"));
      })
      .finally(() => {
        inFlightRef.current.delete(key);
      });
  }, [query, setAvailablePeriods, setFacets, setHasMore, setTabCounts, setThreads, setTotalServerThreads]);

  useEffect(() => {
    const timer = setTimeout(fetchThreads, searchQuery.trim() ? 250 : 0);
    return () => clearTimeout(timer);
  }, [searchQuery, fetchThreads]);

  // Poll live threads every 8s while visible; background worker handles Gmail ingestion.
  usePolling(fetchThreads, 8000);

  const showToast = (msg: string, action?: { label: string; run: () => void }) => {
    if (toastTimer.current) clearTimeout(toastTimer.current);
    setToast({
      message: msg,
      actionLabel: action?.label,
      onAction: action
        ? () => {
            setToast(null);
            action.run();
          }
        : undefined,
    });
    // An Undo stays long enough to be seen and clicked; a plain message goes sooner.
    toastTimer.current = setTimeout(() => setToast(null), action ? 10000 : 3000);
  };

  const handleSyncMailbox = async () => {
    setIsSyncing(true);
    showToast("Connecting to Gmail and checking for new messages...");
    try {
      const res = await syncGmailInbox();
      showToast(res.message);
      fetchThreads(); // with the filters on screen
    } catch {
      showToast("Sync finished.");
    } finally {
      setIsSyncing(false);
    }
  };

  const handleTabChange = useCallback(
    (nextTab: string) => {
      setActiveTab(nextTab);
      localSelectRef.current = "";
      const tabQuery = nextTab && nextTab !== "all" ? `tab=${encodeURIComponent(nextTab)}` : "";
      const threadQuery = selectedThreadId ? `thread=${encodeURIComponent(selectedThreadId)}` : "";
      const qs = [tabQuery, threadQuery].filter(Boolean).join("&");
      router.replace(qs ? `/inbox?${qs}` : "/inbox", { scroll: false });
    },
    [router, selectedThreadId]
  );

  const handleSelectThread = useCallback(
    (id: string) => {
      setSelectedThreadId(id);
      setShowThreadsDrawer(false);
      readOnOpenRef.current = id;
      localSelectRef.current = id;

      const tabQuery = activeTab && activeTab !== "all" ? `tab=${encodeURIComponent(activeTab)}` : "";
      if (id) {
        const target = threads.find((t) => t.id === id);
        setThreads((prev) => prev.map((t) => (t.id === id ? { ...t, isRead: true } : t)));
        void markThreadRead(target?.caseId || id, true);
        const qs = [tabQuery, `thread=${encodeURIComponent(id)}`].filter(Boolean).join("&");
        router.push(`/inbox?${qs}`, { scroll: false });
      } else {
        router.push(tabQuery ? `/inbox?${tabQuery}` : "/inbox", { scroll: false });
      }
    },
    [activeTab, router, setThreads, threads]
  );

  const handleMarkUnread = useCallback(
    (id: string) => {
      const target = threads.find((t) => t.id === id);
      readOnOpenRef.current = id; // the open thread is not read again behind his back
      setThreads((prev) => prev.map((t) => (t.id === id ? { ...t, isRead: false } : t)));
      void markThreadRead(target?.caseId || id, false);
      showToast("Marked as unread.");
    },
    [setThreads, threads]
  );

  const handleLoadMore = useCallback(async () => {
    if (isLoadingMore || !hasMore) return;
    setIsLoadingMore(true);
    const key = queryKeyRef.current;
    try {
      // A row fetched alone for a link is outside the paging, so it does not move the offset.
      const paged = threads.filter((t) => !fetchedByIdRef.current.has(t.id)).length;
      const { threads: moreThreads, hasMore: more, isLive } = await getInboxThreads({ ...query, limit: 20, offset: paged });
      // A failed request says nothing about whether there is more: keep the button.
      if (!isLive || queryKeyRef.current !== key) return;
      if (moreThreads.length > 0) {
        setThreads((prev) => {
          const existingIds = new Set(prev.map((t) => t.id));
          return [...prev, ...moreThreads.filter((t) => !existingIds.has(t.id))];
        });
      }
      setHasMore(Boolean(more));
    } catch (err) {
      console.warn("Failed to load more threads:", err);
    } finally {
      setIsLoadingMore(false);
    }
  }, [query, hasMore, isLoadingMore, setHasMore, setThreads, threads]);

  const handleApproveDraft = async (
    threadId: string,
    draftText: string,
    outboundChannel: "whatsapp" | "gmail",
    replyToMessageId?: string,
    forceManualReply = false,
    attachmentIds?: string[],
    sendMode?: "send" | "draft",
    recipients?: SendRecipients
  ): Promise<boolean | "draft_saved" | "unconfirmed"> => {
    if (notYetFresh()) return false;
    const targetThread = threads.find((t) => t.id === threadId);
    const caseId = targetThread?.caseId || targetThread?.id || threadId;
    const approvalId = targetThread?.approvalId;
    const hasPendingApproval = Boolean(
      !forceManualReply &&
        approvalId &&
        approvalId !== targetThread?.id &&
        approvalId !== `case-${caseId}` &&
        targetThread?.status === "needs_approval" &&
        targetThread?.draftProposal
    );
    const effectiveMsg = replyToMessageId
      ? targetThread?.messages?.find((m) => m.id === replyToMessageId)
      : undefined;

    const result = await approveOrReply({
      approve:
        hasPendingApproval && approvalId
          ? () => approveInboxDraft(approvalId, "d1", draftText, effectiveMsg?.id, attachmentIds, sendMode, recipients)
          : undefined,
      reply: () => sendThreadReply(caseId, draftText, outboundChannel, effectiveMsg?.id, attachmentIds, sendMode, recipients),
    });

    const outcome = sendOutcome(result);
    if (outcome.kind === "refused") {
      showToast(outcome.message);
      return false;
    }
    if (outcome.kind === "draft_saved") {
      showToast("Draft saved to Gmail. Not sent yet.");
      return "draft_saved";
    }
    if (outcome.kind !== "sent") {
      // Not confirmed: no outgoing bubble, and the used draft goes so it is not approved again.
      setThreads((prev) => prev.map((t) => (t.id === threadId ? { ...t, draftProposal: undefined } : t)));
      showToast(`${outcome.message} Your text stays in the reply box. Check the thread before sending it again.`);
      return "unconfirmed";
    }

    const replyToObj = effectiveMsg
      ? {
          id: effectiveMsg.id,
          sender: effectiveMsg.senderName || targetThread?.senderName || "Tenant",
          text: effectiveMsg.body?.replace(/^["']|["']$/g, "").slice(0, 80) || "",
        }
      : undefined;

    const now = new Date();
    const newMsg = {
      id: `out-${Date.now()}`,
      sender: "owner" as const,
      senderName: "Harjot Singh",
      senderContact: "+31 20 000 0001",
      sentAt: now.toISOString(),
      timeFormatted: formatClock(now),
      body: draftText,
      channel: outboundChannel,
      replyTo: replyToObj,
    };

    setThreads((prev) =>
      prev.map((t) =>
        t.id === threadId
          ? {
              ...t,
              status: "approved" as const,
              isRead: true,
              latestSnippet: draftText,
              messages: [...(t.messages || []), newMsg],
              draftProposal: undefined,
            }
          : t
      )
    );
    showToast(outcome.message);
    return true;
  };

  const handleRejectDraft = async (threadId: string) => {
    if (notYetFresh()) return;
    const target = threads.find((t) => t.id === threadId);
    const approvalId = target?.approvalId || target?.id || threadId;
    setThreads((prev) =>
      // The rejected text leaves the composer at once, so it cannot be sent again as a typed reply.
      prev.map((t) => (t.id === threadId ? { ...t, status: "rejected" as const, draftProposal: undefined } : t))
    );
    await approveInboxDraft(approvalId, "rej");
    showToast("Draft dismissed. Thread remains in queue.");
  };

  const handleReopen = async (threadId: string) => {
    const target = threads.find((t) => t.id === threadId);
    const caseId = target?.caseId || threadId;
    const reopened = await reopenThread(caseId);
    if (!reopened.ok) {
      showToast(reopenMessage(reopened));
      return;
    }
    // The server restored the drafts Done expired: take the thread (and its drafts) back from it at once.
    const fresh = await fetchInboxThreadById(caseId);
    setThreads((prev) =>
      prev.map((t) => (t.id === threadId ? (fresh ? { ...fresh, id: t.id } : { ...t, status: "needs_approval" as const }) : t))
    );
    showToast(reopenMessage(reopened));
  };

  const handleMarkDone = async (threadId: string) => {
    const target = threads.find((t) => t.id === threadId);
    setThreads((prev) =>
      prev.map((t) =>
        t.id === threadId
          ? { ...t, status: "closed" as const, isRead: true, snoozedUntil: null, draftProposal: undefined }
          : t
      )
    );
    const ok = await markThreadDone(target?.caseId || threadId);
    if (!ok) {
      // Not saved: the thread and its drafts stay as they were, never closed on screen only.
      if (target) setThreads((prev) => prev.map((t) => (t.id === threadId ? target : t)));
      showToast("Could not mark the thread done. Nothing changed.");
      return;
    }
    showToast("Thread marked as done.", { label: "Undo", run: () => void handleReopen(threadId) });
  };

  const handleSnooze = async (threadId: string) => {
    const target = threads.find((t) => t.id === threadId);
    const res = await snoozeThread(target?.caseId || threadId);
    if (res.snoozedUntil) {
      setThreads((prev) =>
        prev.map((t) => (t.id === threadId ? { ...t, snoozedUntil: res.snoozedUntil, isRead: true } : t))
      );
    }
    showToast("Thread snoozed until tomorrow 09:00.");
  };

  // The shown name stays the sender's own (Reply-To first); linking only clears the unregistered banner.
  const handleTenantLinked = (threadId: string) => {
    setThreads((prev) =>
      prev.map((t) =>
        t.id === threadId ? { ...t, isUnregisteredSender: false } : t
      )
    );
  };

  const tabs: FilterTab[] = useMemo(() => {
    // The server counts every thread, not only the rows loaded here.
    const snoozedCnt = tabCounts.snoozed ?? 0;
    return [
      { id: "needs_you", label: t("inbox.needs_you"), count: tabCounts.needs_you ?? 0 },
      { id: "unread", label: "Unread", count: tabCounts.unread || undefined },
      ...(snoozedCnt > 0 ? [{ id: "snoozed", label: "Snoozed", count: snoozedCnt }] : []),
      { id: "all", label: t("inbox.all") },
      { id: "done", label: t("inbox.done") },
    ];
  }, [tabCounts, t]);

  const sortOptions: SortChoice[] = [
    { id: "urgency", label: "Sort: Urgent + Latest" },
    { id: "latest", label: "Sort: Latest" },
    { id: "oldest", label: "Sort: Oldest" },
  ];

  const filterGroups: FilterGroup[] = useMemo(() => {
    const countOf = (optionId: string) => facetCount(facets, optionId);
    const years = extractPeriodYears(availablePeriods);
    return [
      {
        id: "urg",
        title: t("inbox.filter_urgency", "Urgency"),
        options: [
          { id: "urg_emergency", label: "Emergency", count: countOf("urg_emergency") },
          { id: "urg_high", label: "Urgent", count: countOf("urg_high") },
          { id: "urg_low", label: "Low", count: countOf("urg_low") },
        ],
      },
      {
        id: "period",
        title: t("inbox.filter_period", "Period"),
        options: [
          { id: "period_this_week", label: "This week", count: countOf("period_this_week") },
          ...availablePeriods.map((p) => ({
            id: `period_${p}`,
            label: formatPeriodLabel(p),
            count: countOf(`period_${p}`),
          })),
          ...years.map((y) => ({
            id: `period_${y}`,
            label: `Year ${y}`,
            count: countOf(`period_${y}`),
          })),
        ],
      },
      {
        id: "who",
        title: t("inbox.filter_who", "Who"),
        options: [
          { id: "who_tenants", label: t("inbox.tenants", "Tenants"), count: countOf("who_tenants") },
          { id: "who_contractors", label: t("inbox.contractors", "Contractors"), count: countOf("who_contractors") },
          { id: "who_legal", label: t("inbox.legal", "Legal"), count: countOf("who_legal") },
          { id: "who_vve", label: t("inbox.vve", "VvE"), count: countOf("who_vve") },
          { id: "who_business", label: t("inbox.business", "Business"), count: countOf("who_business") },
          { id: "who_leads", label: t("inbox.leads", "Leads"), count: countOf("who_leads") },
          { id: "who_others", label: t("inbox.others", "Others"), count: countOf("who_others") },
        ],
      },
      {
        id: "channel",
        title: t("inbox.filter_channel", "Channel"),
        options: [
          { id: "ch_whatsapp", label: t("inbox.whatsapp", "WhatsApp"), count: countOf("ch_whatsapp") },
          { id: "ch_gmail", label: t("inbox.gmail", "Gmail"), count: countOf("ch_gmail") },
          { id: "ch_portal", label: t("inbox.portal", "Portal"), count: countOf("ch_portal") },
        ],
      },
      {
        id: "type",
        title: t("inbox.filter_type", "Type"),
        options: SHOWN_CATEGORIES.map((c) => ({
          id: `type_${c}`,
          label: t(`category.${c}`, categoryLabel(c) ?? c),
          count: countOf(`type_${c}`),
        })),
      },
    ];
  }, [availablePeriods, facets, t]);

  const handleFilterToggle = (id: string) => {
    setSelectedFilterIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const filteredAndSortedThreads = useMemo(() => {
    // The server already filtered and searched; keep the currently open unread row visible until tab switch.
    const result = threads.filter(
      (t) =>
        (matchesTab(t, effectiveTab) || (effectiveTab === "unread" && t.id === selectedThreadId)) &&
        matchesFilters(t, effectiveFilterIds)
    );

    const urgencyTier = (t: InboxThread) => {
      if (t.urgency === "emergency") return 0;
      if (t.urgency === "high" || isUrgent(t)) return 1;
      if (t.urgency === "normal") return 2;
      return 3;
    };
    result.sort((a, b) => {
      if (sortBy === "urgency") {
        const diff = urgencyTier(a) - urgencyTier(b);
        if (diff !== 0) return diff;
      }
      const dateA = new Date(a.receivedAt).getTime() || 0;
      const dateB = new Date(b.receivedAt).getTime() || 0;
      return sortBy === "oldest" ? dateA - dateB : dateB - dateA;
    });

    return result;
  }, [threads, effectiveTab, effectiveFilterIds, sortBy]);


  const activeThread = findMatchingThread(threads, selectedThreadId) || null;

  // Gmail keyboard shortcuts (j/k, c, r, e, b, Shift+U, ?). The latest handler runs; the listener is added once.
  const shortcutRef = useRef<(e: KeyboardEvent) => void>(() => {});
  useEffect(() => {
    shortcutRef.current = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (el && (["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.isContentEditable)) return;
      if (el?.closest?.("[role=dialog]") && e.key !== "Escape") return;
      const action = inboxShortcut(e);
      if (!action) return;
      const list = filteredAndSortedThreads;
      const at = list.findIndex((t) => t.id === selectedThreadId);
      const id = activeThread?.id;
      if (action === "next" && at < list.length - 1) handleSelectThread(list[at + 1].id);
      else if (action === "prev" && at > 0) handleSelectThread(list[at - 1].id);
      else if (action === "compose") openCompose();
      else if (action === "done" && id) void handleMarkDone(id);
      else if (action === "snooze" && id) void handleSnooze(id);
      else if (action === "unread" && id) handleMarkUnread(id);
      else if (action === "reply" && id) window.dispatchEvent(new Event(REPLY_SHORTCUT_EVENT));
      else if (action === "help") setIsShortcutHelpOpen(true);
      else if (action === "close" && isShortcutHelpOpen) setIsShortcutHelpOpen(false);
      else return;
      e.preventDefault();
    };
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => shortcutRef.current(e);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  const unreadOpenId = activeThread && activeThread.isRead === false && threadParam ? activeThread.id : "";
  const readOnOpenRef = useRef("");
  useEffect(() => {
    // Once per opening, so "Mark unread" on the open thread stays unread.
    if (!unreadOpenId || readOnOpenRef.current === unreadOpenId || !freshRef.current) return;
    readOnOpenRef.current = unreadOpenId;
    setThreads((prev) => prev.map((t) => (t.id === unreadOpenId ? { ...t, isRead: true } : t)));
    void markThreadRead(unreadOpenId.replace(/^case-/, ""), true);
    // `threads` re-runs this once this visit's fetch lands, for a row that was already cached.
  }, [unreadOpenId, threads, setThreads]);
  const isSinglePaneMode = isMobile || layoutMode === "list";
  const isConversationOpen = Boolean(selectedThreadId && isSinglePaneMode);

  const { setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo } = superAgent;
  useEffect(() => {
    // The cleanup matters: without it the next page would still ask about this mail.
    return bindThreadContext(
      { setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo },
      activeThread
    );
  }, [activeThread, setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo]);

  const toggleSelectAll = () => {
    if (checkedIds.size > 0 && checkedIds.size >= filteredAndSortedThreads.length) {
      setCheckedIds(new Set());
    } else {
      setCheckedIds(new Set(filteredAndSortedThreads.map((t) => t.id)));
    }
  };

  const toggleCheckRow = (id: string) => {
    setCheckedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const runBulkAction = async (kind: "done" | "read" | "snooze") => {
    const ids = Array.from(checkedIds);
    setCheckedIds(new Set());
    for (const id of ids) {
      if (kind === "done") await handleMarkDone(id);
      if (kind === "snooze") await handleSnooze(id);
      if (kind === "read") {
        const target = threads.find((t) => t.id === id);
        setThreads((prev) => prev.map((t) => (t.id === id ? { ...t, isRead: true } : t)));
        await markThreadRead(target?.caseId || id, true);
      }
    }
  };

  const SplitIcon = layoutMode === "vertical" ? Columns2 : layoutMode === "horizontal" ? Rows2 : List;
  const splitLabel =
    layoutMode === "vertical" ? "Vertical split" : layoutMode === "horizontal" ? "Horizontal split" : "List only";

  const inboxHeaderStrip = (
    <>
      <div className="flex items-center gap-2 min-w-0">
        {filteredAndSortedThreads.length > 0 && (
          <label className="inline-flex items-center gap-1.5 cursor-pointer select-none text-[11.5px] text-[var(--ink-2)]">
            <input
              type="checkbox"
              checked={checkedIds.size > 0 && checkedIds.size >= filteredAndSortedThreads.length}
              onChange={toggleSelectAll}
              title="Select all visible"
              aria-label="Select all visible threads"
              className="w-3.5 h-3.5 rounded border-[var(--line-2)] text-[var(--accent)] focus:ring-[var(--accent)] cursor-pointer"
            />
            <span className="hidden @[340px]/filter:inline font-medium">All</span>
          </label>
        )}
        {totalServerThreads > 0 && (
          <span className="text-[11px] font-mono text-[var(--ink-3)] tabular-nums truncate">
            1–{filteredAndSortedThreads.length} of {totalServerThreads}
          </span>
        )}
      </div>

      <div className="flex items-center gap-1.5 shrink-0">
        <button
          type="button"
          onClick={() => openCompose()}
          className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-lg bg-[#0A1B2F] hover:bg-[#142c47] text-white text-[12px] font-semibold transition-all cursor-pointer shadow-2xs shrink-0"
          title="Compose new message (c)"
        >
          <PenSquare className="w-3.5 h-3.5" />
          <span>Compose</span>
        </button>
        <button
          type="button"
          onClick={cycleLayoutMode}
          className="hidden lg:inline-flex items-center gap-1 h-7 px-2 rounded-lg border border-[var(--line)]/70 bg-transparent hover:bg-[var(--selected)] text-[var(--ink-2)] hover:text-[var(--ink)] text-[11.5px] transition-colors cursor-pointer shrink-0"
          title={`Layout: ${splitLabel} (click to switch)`}
          aria-label={`Switch layout (${splitLabel})`}
        >
          <SplitIcon className="w-3.5 h-3.5" />
        </button>
      </div>
    </>
  );

  return (
    <WorkspaceShell
      pageTitle="Inbox"
      hideSearch
      onSyncMailbox={handleSyncMailbox}
      isSyncing={isSyncing}
      agentContext={
        activeThread
          ? [activeThread.subject || activeThread.latestSnippet, activeThread.unitLabel].filter(Boolean).join(" · ")
          : "All Communications"
      }
      onAgentAction={(actionType) => {
        if (actionType === "approve_queue_item" && activeThread) {
          handleApproveDraft(
            activeThread.id,
            activeThread.draftProposal?.drafts[0]?.text || "",
            activeThread.channel === "whatsapp" ? "whatsapp" : "gmail"
          );
        } else {
          showToast(`Action dispatched from Assistant: ${actionType}`);
        }
      }}
    >
      <div
        className={cn(
          "flex flex-1 min-h-0 overflow-hidden bg-white min-w-0 relative",
          !isMobile && layoutMode === "horizontal" ? "flex-col" : "flex-row"
        )}
      >
        {/* Backdrop when slide-over threads drawer is open in List mode */}
        {layoutMode === "list" && showThreadsDrawer && isConversationOpen && (
          <div
            className="hidden lg:block lg:absolute lg:inset-0 z-20 bg-black/15"
            onClick={() => setShowThreadsDrawer(false)}
            aria-hidden="true"
          />
        )}

        {/* Thread List Pane */}
        <div
          style={
            !isMobile && layoutMode === "vertical"
              ? { width: listWidth }
              : !isMobile && layoutMode === "horizontal"
                ? { height: listHeight }
                : undefined
          }
          className={cn(
            "flex flex-col overflow-hidden bg-[var(--pane)] min-w-0 min-h-0",
            !isMobile && layoutMode !== "list" && "shrink-0",
            isMobile || layoutMode === "list" ? "w-full flex-1" : "",
            isConversationOpen && !(layoutMode === "list" && showThreadsDrawer) ? "hidden" : "flex",
            layoutMode === "list" && showThreadsDrawer && isConversationOpen
              ? "lg:absolute lg:left-0 lg:top-0 lg:bottom-0 lg:w-[360px] lg:z-30 lg:shadow-2xl lg:border-r lg:border-[var(--line)]"
              : ""
          )}
        >
          <FilterBar
            tabs={tabs}
            activeTab={activeTab}
            onTabChange={handleTabChange}
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            filterGroups={filterGroups}
            selectedFilterIds={selectedFilterIds}
            onFilterToggle={handleFilterToggle}
            onClearFilters={() => setSelectedFilterIds([])}
            sortOptions={sortOptions}
            sortBy={sortBy}
            onSortChange={setSortBy}
            searchPlaceholder="Search, or try from:tenants is:unread  (/ to focus, ? for shortcuts)"
            headerStrip={inboxHeaderStrip}
          />

          {/* Gmail-style Bulk Action Strip when threads are checked */}
          {checkedIds.size > 0 && (
            <div className="px-3 py-1.5 bg-blue-50/90 border-b border-blue-200 flex items-center justify-between gap-2 text-xs shrink-0">
              <span className="font-semibold text-[#0A1B2F]">{checkedIds.size} selected</span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void runBulkAction("read")}
                  className="px-2 py-1 rounded bg-white border border-blue-200 hover:bg-blue-100 text-[11px] font-semibold inline-flex items-center gap-1 cursor-pointer"
                >
                  <MailOpen className="w-3 h-3" /> Read
                </button>
                <button
                  type="button"
                  onClick={() => void runBulkAction("snooze")}
                  className="px-2 py-1 rounded bg-white border border-blue-200 hover:bg-blue-100 text-[11px] font-semibold inline-flex items-center gap-1 cursor-pointer"
                >
                  <Clock className="w-3 h-3" /> Snooze
                </button>
                <button
                  type="button"
                  onClick={() => void runBulkAction("done")}
                  className="px-2 py-1 rounded bg-[#0A1B2F] text-white hover:bg-[#142c47] text-[11px] font-semibold inline-flex items-center gap-1 cursor-pointer"
                >
                  <Check className="w-3 h-3" /> Done
                </button>
              </div>
            </div>
          )}

          <div className="flex-1 min-h-0 overflow-hidden pb-[calc(3.5rem+env(safe-area-inset-bottom))] lg:pb-0">
            <InboxThreadList
              threads={filteredAndSortedThreads}
              loadState={threads.length > 0 && loadState === "error" ? "ready" : loadState}
              isFiltered={Boolean(searchQuery.trim()) || selectedFilterIds.length > 0}
              groupByUrgency={sortBy === "urgency"}
              oldestFirst={sortBy === "oldest"}
              selectedThreadId={activeThread?.id || ""}
              checkedIds={checkedIds}
              onToggleCheck={toggleCheckRow}
              onSelectThread={handleSelectThread}
              onDone={handleMarkDone}
              onSnooze={handleSnooze}
              onMarkUnread={handleMarkUnread}
              hasMore={hasMore}
              isLoadingMore={isLoadingMore}
              onLoadMore={handleLoadMore}
              className={layoutMode === "horizontal" ? "border-r-0 border-b border-[var(--line)]" : ""}
            />
          </div>
        </div>

        {/* Resizable Split Handle between Thread List and Reading Pane */}
        {!isMobile && layoutMode === "vertical" && (
          <ResizeHandle
            orientation="horizontal"
            ariaLabel="Resize thread list"
            onDragDelta={resizeListWidth}
            onDragEnd={commitListWidth}
            onDoubleClick={resetListWidth}
          />
        )}
        {!isMobile && layoutMode === "horizontal" && (
          <ResizeHandle
            orientation="vertical"
            ariaLabel="Resize thread list height"
            onDragDelta={resizeListHeight}
            onDragEnd={commitListHeight}
            onDoubleClick={resetListHeight}
          />
        )}

        {/* Reading / Conversation Pane */}
        <div
          className={cn(
            "flex-1 min-w-0 min-h-0 flex flex-col overflow-hidden bg-[var(--pane)]",
            isConversationOpen
              ? "flex pb-[calc(3.5rem+env(safe-area-inset-bottom))] md:pb-0"
              : isSinglePaneMode
                ? "hidden"
                : "hidden lg:flex"
          )}
        >
          <InboxConversationView
            canSend={() => !notYetFresh()}
            thread={activeThread}
            isLoading={Boolean(selectedThreadId && !activeThread)}
            initialDraft={draftParam}
            onBack={() => handleSelectThread("")}
            showBackOnDesktop={layoutMode === "list"}
            showThreadsButton={layoutMode === "list"}
            threadCount={filteredAndSortedThreads.length}
            isThreadsDrawerOpen={showThreadsDrawer}
            onToggleThreadsDrawer={() => setShowThreadsDrawer((v) => !v)}
            onApproveDraft={(threadId, text, chan, replyToId, attachmentIds, sendMode, recipients) =>
              handleApproveDraft(threadId, text, chan, replyToId, false, attachmentIds, sendMode, recipients)
            }
            onRejectDraft={handleRejectDraft}
            onSendManualReply={(threadId, text, replyToId, attachmentIds, sendMode, recipients) => {
              const chan = activeThread?.channel === "gmail" ? "gmail" : "whatsapp";
              return handleApproveDraft(threadId, text, chan, replyToId, true, attachmentIds, sendMode, recipients);
            }}
            onMarkDone={handleMarkDone}
            onReopen={handleReopen}
            onSnooze={handleSnooze}
            onMarkUnread={handleMarkUnread}
            onTenantLinked={handleTenantLinked}
          />
        </div>
      </div>

      {isShortcutHelpOpen && <ShortcutHelp onClose={() => setIsShortcutHelpOpen(false)} />}

      {toast && (
        <div className="fixed bottom-6 right-6 z-50 bg-[#0A0A0A] text-[#FFFFFF] text-[13px] font-semibold px-4 py-2.5 rounded-[12px] shadow-lg flex items-center gap-2.5 animate-in fade-in slide-in-from-bottom-2 duration-150">
          <Check className="w-4 h-4 text-[#1a73e8]" />
          <span>{toast.message}</span>
          {toast.onAction && (
            <button
              type="button"
              onClick={toast.onAction}
              className="ml-1 underline underline-offset-2 text-[#8ab4f8] hover:text-white cursor-pointer"
            >
              {toast.actionLabel}
            </button>
          )}
        </div>
      )}
    </WorkspaceShell>
  );
}

export default function InboxPage() {
  return (
    <Suspense fallback={<div className="min-h-dvh bg-[var(--bg)]" />}>
      <InboxContent />
    </Suspense>
  );
}
