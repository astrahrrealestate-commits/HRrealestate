"use client";

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Check } from "lucide-react";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { DashboardHeader } from "@/components/today/DashboardHeader";
import { EmergencyStrip } from "@/components/today/EmergencyStrip";
import { CategoryDesk } from "@/components/today/CategoryDesk";
import { RemindersCard } from "@/components/today/RemindersCard";
import { CalendarApprovalsCard } from "@/components/today/CalendarApprovalsCard";
import { BrixxAttentionCard } from "@/components/today/BrixxAttentionCard";
import { UpcomingBillingsCard } from "@/components/today/UpcomingBillingsCard";
import { bindAskAstraContext, clearAskAstraContext } from "@/lib/askAstraContext";
import { formatLongDay } from "@/lib/clock";
import { formatSyncedTime } from "@/lib/dashboardFormat";
import { useDashboardData } from "@/hooks/useDashboardData";
import { useSuperAgent } from "@/context/SuperAgentContext";
import { useAuth } from "@/context/AuthContext";
import { useLanguage } from "@/context/LanguageContext";

export default function TodayPage() {
  const router = useRouter();
  const superAgent = useSuperAgent();
  const { setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo } = superAgent;
  useEffect(
    () => () =>
      clearAskAstraContext({ setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo }),
    [setCurrentPageName, setSelectedContext, setActivePageItem, setActiveDrawerInfo]
  );

  const { user, canAccess } = useAuth();
  const { t } = useLanguage();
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

  const canAccessInbox = canAccess("inbox");
  const canAccessMoney = canAccess("money");

  const {
    countsKnown,
    needsYouCount,
    urgentCount,
    urgentHref,
    emergencyCount,
    sentThisWeekKnown,
    sentThisWeekCount,
    syncedAt,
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
    upcomingBillingsTotalEur,
    upcomingBillingsCount,
    rentDataAvailable,
    rentKnown,
    briefingKind,
    setBriefingKind,
    briefingData,
    isSyncing,
    syncMailbox,
  } = useDashboardData({
    canAccessInbox,
    canAccessMoney,
  });

  const handleSyncMailbox = useCallback(async () => {
    const msg = await syncMailbox();
    showToast(msg);
  }, [syncMailbox, showToast]);

  const firstName = user?.name?.trim().split(/\s+/)[0] ?? "";
  const syncedTime = formatSyncedTime(syncedAt);

  return (
    <WorkspaceShell
      pageTitle="Main Dashboard"
      pendingCount={countsKnown ? needsYouCount : undefined}
      onSyncMailbox={handleSyncMailbox}
      isSyncing={isSyncing}
      agentPageName="Today"
      agentContext={
        countsKnown
          ? `${needsYouCount} need you · ${urgentCount} urgent · ${dueRemindersCount} reminders due`
          : undefined
      }
      onAgentAction={(actionType) => {
        if (actionType === "approve_queue_item") {
          router.push("/inbox");
        } else {
          showToast(`Action triggered: ${actionType}`);
        }
      }}
    >
      <main className="@container/dashboard flex-1 w-full max-w-[1400px] mx-auto px-4 sm:px-6 lg:px-8 pt-5 sm:pt-7 pb-24 md:pb-12 space-y-5 overflow-y-auto overflow-x-hidden min-w-0">
        <DashboardHeader
          clientDay={clientDay}
          syncedTime={syncedTime}
          firstName={firstName}
          briefingKind={briefingKind}
          onChangeBriefingKind={setBriefingKind}
          briefingData={briefingData}
          countsKnown={countsKnown}
          needsYouCount={needsYouCount}
          urgentCount={urgentCount}
          urgentHref={urgentHref}
          dueRemindersCount={dueRemindersCount}
          sentThisWeekKnown={sentThisWeekKnown}
          sentThisWeekCount={sentThisWeekCount}
        />

        <EmergencyStrip emergencyCount={emergencyCount} href={urgentHref} />

        {/* Container-responsive 2-column workbench: collapses cleanly when Astra is expanded */}
        <div className="grid grid-cols-1 @[960px]/dashboard:grid-cols-12 gap-6 items-start">
          {/* Left: Full 6-Category Email & Commitments Desk */}
          <div className="min-w-0 @[960px]/dashboard:col-span-7">
            <CategoryDesk
              onAskAstra={(action) => {
                bindAskAstraContext(superAgent, action);
                superAgent.setIsOpen(true);
              }}
            />
          </div>

          {/* Right: Daily Operations Rail (Reminders & Bills, Visits, BRIXX, Upcoming Rent Due) */}
          <aside className="min-w-0 @[960px]/dashboard:col-span-5 space-y-5">
            <RemindersCard
              items={reminders}
              known={remindersKnown}
              onAdd={addReminder}
              onComplete={completeReminder}
              onSnooze={snoozeReminder}
              onDelete={removeReminder}
              onFeedback={showToast}
            />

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
              urgentTotal={urgentBrixx}
              onlyUrgent={false}
            />

            {canAccessMoney && rentDataAvailable && upcomingBillings.length > 0 && (
              <UpcomingBillingsCard
                items={upcomingBillings}
                totalEur={upcomingBillingsTotalEur}
                totalCount={upcomingBillingsCount}
                known={rentKnown}
                dataAvailable={rentDataAvailable}
              />
            )}
          </aside>
        </div>

        <footer className="border-t border-[var(--line)] pt-4 flex items-center justify-end text-[12px] text-[var(--ink-3)]">
          <Link
            href="/inbox"
            className="inline-flex items-center gap-1 font-medium text-[var(--ink-2)] hover:text-[var(--ink)] whitespace-nowrap"
          >
            <span>{t("today.open_full_inbox")}</span>
            <ArrowRight className="w-3 h-3 stroke-[1.5]" />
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
