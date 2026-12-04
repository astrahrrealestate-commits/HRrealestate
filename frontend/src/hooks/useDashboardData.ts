"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  completeDashboardReminder,
  createDashboardReminder,
  deleteDashboardReminder,
  getDashboardAttention,
  getDashboardBriefing,
  getDashboardPulse,
  getDashboardReminders,
  getInboxStats,
  getRentLedger,
  snoozeDashboardReminder,
  syncGmailInbox,
  type AttentionItem,
  type CreateReminderPayload,
  type DashboardReminder,
  type InboxStats,
  type RentLedgerResponse,
} from "@/lib/api";
import { useCachedState } from "@/hooks/useCachedState";
import { usePolling } from "@/hooks/usePolling";
import { countDueReminders, sortUpcomingBillings } from "@/lib/dashboardFormat";
import type { PulseMetrics } from "@/types/dashboard";

export interface BriefingPayload {
  headline: string;
  summarySentence: string;
  executiveSummary?: string;
  generatedAt?: string;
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

interface UseDashboardDataOptions {
  canAccessInbox: boolean;
  canAccessMoney: boolean;
}

/**
 * Coordinates the Daily Operations Dashboard streams:
 * - Fast 30s polling: inbox stats, pulse metrics, BRIXX attention, and owner reminders.
 * - On-mount & tab-focus refresh: pending rent invoices (only when money access is granted).
 */
export function useDashboardData({ canAccessInbox, canAccessMoney }: UseDashboardDataOptions) {
  const [inboxStats, setInboxStats] = useCachedState<InboxStats | null>("today.inboxStats", null);
  const [attentionItems, setAttentionItems] = useCachedState<AttentionItem[]>("today.attention", []);
  const [attentionTotal, setAttentionTotal] = useCachedState<number>("today.attentionTotal", 0);
  const [urgentBrixx, setUrgentBrixx] = useCachedState<number>("today.urgentBrixx", 0);
  const [metrics, setMetrics] = useCachedState<PulseMetrics | null>("today.metrics", null);
  const [reminders, setReminders] = useCachedState<DashboardReminder[]>("today.reminders", []);
  const [remindersKnown, setRemindersKnown] = useState(false);
  const [pendingLedger, setPendingLedger] = useCachedState<RentLedgerResponse | null>(
    "today.pendingLedger",
    null
  );
  const [briefingKind, setBriefingKind] = useState<"daily" | "weekly">("daily");
  const [briefings, setBriefings] = useCachedState<Partial<Record<"daily" | "weekly", BriefingPayload>>>(
    "today.briefing",
    {}
  );
  const [isSyncing, setIsSyncing] = useState(false);

  const refreshFast = useCallback(async () => {
    const [statsRes, pulseRes, attentionRes, remindersRes] = await Promise.allSettled([
      canAccessInbox ? getInboxStats() : Promise.resolve(null),
      getDashboardPulse(),
      getDashboardAttention(),
      getDashboardReminders(),
    ]);
    if (statsRes.status === "fulfilled" && statsRes.value) {
      setInboxStats(statsRes.value);
    }
    if (pulseRes.status === "fulfilled" && pulseRes.value.isLive && pulseRes.value.metrics) {
      setMetrics(pulseRes.value.metrics);
    }
    if (attentionRes.status === "fulfilled" && attentionRes.value.isLive) {
      setAttentionItems(attentionRes.value.items);
      setAttentionTotal(attentionRes.value.total);
      setUrgentBrixx(attentionRes.value.urgentExcludingRent);
    }
    if (remindersRes.status === "fulfilled") {
      if (remindersRes.value.isLive) {
        setReminders(remindersRes.value.items);
      }
      setRemindersKnown(true);
    }
  }, [
    canAccessInbox,
    setAttentionItems,
    setAttentionTotal,
    setInboxStats,
    setMetrics,
    setReminders,
    setUrgentBrixx,
  ]);

  usePolling(refreshFast, 30000);

  const refreshSlow = useCallback(async () => {
    if (!canAccessMoney) return;
    const data = await getRentLedger({ status: "pending" });
    if (data) setPendingLedger(data);
  }, [canAccessMoney, setPendingLedger]);

  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      if (active) void refreshSlow();
    }, 120);
    const onFocus = () => {
      if (document.visibilityState === "visible") {
        void refreshSlow();
      }
    };
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      active = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [refreshSlow]);

  useEffect(() => {
    let mounted = true;
    getDashboardBriefing(briefingKind).then((res) => {
      if (mounted && res.isLive && res.data) {
        const data = res.data as BriefingPayload;
        setBriefings((prev) => ({ ...prev, [briefingKind]: data }));
      }
    });
    return () => {
      mounted = false;
    };
  }, [briefingKind, setBriefings]);

  const syncMailbox = useCallback(async (): Promise<string> => {
    setIsSyncing(true);
    try {
      const res = await syncGmailInbox();
      await Promise.allSettled([refreshFast(), refreshSlow()]);
      return res.message;
    } catch {
      return "Sync finished.";
    } finally {
      setIsSyncing(false);
    }
  }, [refreshFast, refreshSlow]);

  const addReminder = useCallback(
    async (payload: CreateReminderPayload): Promise<DashboardReminder | null> => {
      const created = await createDashboardReminder(payload);
      if (created) {
        await refreshFast();
      }
      return created;
    },
    [refreshFast]
  );

  const completeReminder = useCallback(
    async (id: string): Promise<{ nextReminder: DashboardReminder | null } | null> => {
      const res = await completeDashboardReminder(id);
      if (res) {
        await refreshFast();
        return { nextReminder: res.next_reminder };
      }
      return null;
    },
    [refreshFast]
  );

  const snoozeReminder = useCallback(
    async (id: string, days = 1): Promise<boolean> => {
      const ok = await snoozeDashboardReminder(id, days);
      if (ok) {
        setReminders((prev) => prev.filter((r) => r.id !== id));
        await refreshFast();
      }
      return ok;
    },
    [refreshFast, setReminders]
  );

  const removeReminder = useCallback(
    async (id: string): Promise<boolean> => {
      const ok = await deleteDashboardReminder(id);
      if (ok) {
        setReminders((prev) => prev.filter((r) => r.id !== id));
      }
      return ok;
    },
    [setReminders]
  );

  const countsKnown = inboxStats !== null;
  const needsYouCount = inboxStats?.needsYouCount ?? 0;
  const urgentMailCount = inboxStats?.urgentNeedsYouCount ?? 0;
  const urgentCount = urgentMailCount + urgentBrixx;
  const emergencyCount = metrics?.emergencyCount ?? 0;
  const urgentHref = urgentMailCount > 0 ? "/inbox?tab=needs_you&urgency=urgent" : "/maintenance";

  const rentDataAvailable = Boolean(
    metrics?.rentDataAvailable &&
      metrics?.upcomingBillingsEur !== null &&
      metrics?.upcomingBillingsEur !== undefined
  );

  const upcomingBillings = useMemo(
    () => sortUpcomingBillings(pendingLedger?.items ?? [], 4),
    [pendingLedger]
  );

  const dueRemindersCount = useMemo(() => countDueReminders(reminders), [reminders]);

  return {
    countsKnown,
    needsYouCount,
    urgentCount,
    urgentHref,
    emergencyCount,
    sentThisWeekKnown: metrics !== null,
    sentThisWeekCount: metrics?.autonomousActionsWeek ?? 0,
    syncedAt: metrics?.syncedAt ?? null,
    attentionItems,
    attentionTotal,
    urgentBrixx,
    reminders,
    remindersKnown,
    dueRemindersCount,
    addReminder,
    completeReminder,
    snoozeReminder,
    removeReminder,
    upcomingBillings,
    upcomingBillingsTotalEur: rentDataAvailable ? (metrics?.upcomingBillingsEur ?? 0) : null,
    upcomingBillingsCount: rentDataAvailable ? (metrics?.upcomingBillingsCount ?? 0) : 0,
    rentDataAvailable,
    rentKnown: metrics !== null,
    briefingKind,
    setBriefingKind,
    briefingData: briefings[briefingKind] ?? null,
    isSyncing,
    syncMailbox,
  };
}
