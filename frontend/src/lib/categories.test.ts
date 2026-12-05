import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { CategoryDeskData, CategorySummaryItem, DashboardReminder, RentLedgerItem } from "@/lib/api";
import {
  extractPeriodYears,
  formatPeriodLabel,
  normalizeCategoryTab,
  pickInitialCategory,
  tabDisplay,
  fallbackCategorySummaries,
} from "@/lib/categories";
import { CategoryTabs } from "@/components/today/CategoryTabs";
import { CategoryDeskView } from "@/components/today/CategoryDesk";
import { RemindersCard } from "@/components/today/RemindersCard";
import { BrixxAttentionCard } from "@/components/today/BrixxAttentionCard";
import { CalendarApprovalsCard } from "@/components/today/CalendarApprovalsCard";
import { UpcomingBillingsCard } from "@/components/today/UpcomingBillingsCard";
import { DashboardHeader } from "@/components/today/DashboardHeader";
import { pickPriorityBriefItems } from "@/lib/dashboardFormat";
import { DraftCommitments } from "@/components/inbox/DraftCommitments";
import { UnresponsiveRadarCard } from "@/components/today/UnresponsiveRadarCard";
import { Composer } from "@/components/inbox/Composer";
import { LanguageProvider } from "@/context/LanguageContext";

const SUMMARIES: CategorySummaryItem[] = [
  { category: "maintenance", label: "Maintenance", open_actions: 4, urgent: 1 },
  { category: "finance", label: "Finance", open_actions: 2, urgent: 3 },
  { category: "legal", label: "Legal", open_actions: 1, urgent: 1 },
  { category: "business", label: "Business", open_actions: 0, urgent: 0 },
  { category: "administration", label: "Administration", open_actions: 3, urgent: 0 },
  { category: "new_projects", label: "New projects", open_actions: 0, urgent: 0 },
];

describe("Today Category Desk", () => {
  it("selects the category with the most urgent actions and normalizes legacy 'all'", () => {
    expect(pickInitialCategory(SUMMARIES)).toBe("finance");
    expect(normalizeCategoryTab("all", SUMMARIES)).toBe("finance");
    expect(normalizeCategoryTab("maintenance", SUMMARIES)).toBe("maintenance");
  });

  it("keeps an empty category's tab without a count", () => {
    expect(tabDisplay(SUMMARIES[3])).toEqual({ label: "Business", count: null, hasUrgent: false });
    expect(tabDisplay(SUMMARIES[0])).toEqual({ label: "Maintenance", count: 4, hasUrgent: true });

    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(CategoryTabs, {
          summaries: SUMMARIES,
          activeCategory: "finance",
          onSelect: () => {},
        })
      )
    );
    expect(html).toContain('data-category="business"');
    expect(html).not.toContain(">Business</span><span");
    expect(html).toContain("Maintenance");
    expect(html).toContain(">4<");
  });

  it("renders actions in server order with prepared text", () => {
    const desk: CategoryDeskData = {
      brief: "2 quotes above market, 1 reply ready to approve.",
      actions: [
        {
          id: "a-second-alphabetically",
          category: "finance",
          kind: "quote_review",
          title: "Counter Bouwbedrijf X quote",
          why: "€4.800 vs market €3.900–4.200",
          urgency: "high",
          due_at: null,
          case_id: "case-1",
          approval_id: null,
          prepared: "Prepared counter-offer citing 3 market references",
          target_url: "/inbox?thread=case-1",
        },
        {
          id: "a-first-alphabetically",
          category: "finance",
          kind: "approve_draft",
          title: "Approve reply to J. de Vries about the deposit",
          why: "draft ready",
          urgency: "normal",
          due_at: null,
          case_id: "case-2",
          approval_id: "appr-2",
          prepared: "Geachte J. de Vries, wij bevestigen de waarborgsom.",
          target_url: "/inbox?thread=case-2",
        },
      ],
    };

    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(CategoryDeskView, {
          summaries: SUMMARIES,
          activeCategory: "finance",
          desk,
          onSelectCategory: () => {},
          onAskAstra: () => {},
        })
      )
    );

    const firstIdx = html.indexOf("Counter Bouwbedrijf X quote");
    const secondIdx = html.indexOf("Approve reply to J. de Vries about the deposit");
    expect(firstIdx).toBeGreaterThan(-1);
    expect(secondIdx).toBeGreaterThan(firstIdx);
    expect(html).toContain("Prepared counter-offer citing 3 market references");
    expect(html).toContain("Geachte J. de Vries, wij bevestigen de waarborgsom.");
    expect(html).toContain("Review draft");
    expect(html).toContain("Ask Astra");
  });

  it("renders urgency filters and Waiting split sections without BRIXX tab", () => {
    const desk: CategoryDeskData = {
      brief: "1 reply ready to approve.",
      actions: [
        {
          id: "act-emg",
          category: "finance",
          kind: "approve_draft",
          title: "Bailiff notice Singel 1",
          why: "Deadline today",
          urgency: "emergency",
          due_at: null,
          case_id: "case-emg",
          approval_id: "appr-emg",
          prepared: "Akkoord.",
          target_url: "/inbox?thread=case-emg",
          channel: "gmail",
          sender_name: "Jansen Gerechtsdeurwaarders",
          unit_label: "Singel 1",
          has_draft: true,
        },
      ],
      waiting_for_us: [
        {
          id: "wait-us:case-1",
          category: "finance",
          kind: "reply_needed",
          title: "Send signed contract",
          why: "Send signed contract",
          urgency: "high",
          due_at: null,
          case_id: "case-1",
          approval_id: null,
          prepared: null,
          target_url: "/inbox?thread=case-1",
          channel: "whatsapp",
          sender_name: "Sanne",
          waiting_side: "owner",
          waiting_days: 2,
          obligation: "Send signed contract",
        },
      ],
      waiting_for_other: [
        {
          id: "wait-other:case-2",
          category: "finance",
          kind: "overdue_wait",
          title: "Contractor to send quote Friday",
          why: "Contractor to send quote Friday",
          urgency: "normal",
          due_at: null,
          case_id: "case-2",
          approval_id: null,
          prepared: null,
          target_url: "/inbox?thread=case-2",
          channel: "gmail",
          sender_name: "Loodgieter BV",
          waiting_side: "third_party",
          waiting_days: 3,
          overdue_days: 1,
          chase_count: 1,
          wait_status: "chased",
          obligation: "Contractor to send quote Friday",
        },
      ],
    };

    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(CategoryDeskView, {
          summaries: SUMMARIES,
          activeCategory: "finance",
          desk,
          urgencyFilter: "all",
          onSelectUrgency: () => {},
          onSelectCategory: () => {},
          onAskAstra: () => {},
          onChaseFollowup: () => {},
        })
      )
    );
    expect(html).not.toContain('data-category="all"');
    expect(html).toContain("Emergency");
    expect(html).toContain("Urgent");
    expect(html).toContain("Commitments &amp; Chasing Radar");
    expect(html).toContain("Owed by Us");
    expect(html).toContain("Owed by Others");
    expect(html).toContain("1d overdue · Chase 1/2");
    expect(html).toContain("Draft chaser");
    expect(html).toContain("Send signed contract");
    expect(html).toContain("Contractor to send quote Friday");
  });

  it("renders period selector, total radar counts, and period formatting helpers", () => {
    expect(formatPeriodLabel("all")).toBe("All time");
    expect(formatPeriodLabel("this_week")).toBe("This week");
    expect(formatPeriodLabel("2026-11")).toBe("November 2026");
    expect(formatPeriodLabel("2026")).toBe("Year 2026");
    expect(extractPeriodYears(["2026-11", "2026-10", "2025-12"])).toEqual(["2026", "2025"]);

    const desk: CategoryDeskData = {
      brief: "1 reply ready to approve.",
      actions: [],
      available_periods: ["2026-11", "2026-10"],
      waiting_for_us: [
        {
          id: "wait-us:1",
          category: "maintenance",
          kind: "reply_needed",
          title: "Send lease copy",
          why: "Promised",
          urgency: "normal",
          due_at: null,
          case_id: "c1",
          approval_id: null,
          prepared: null,
          target_url: "/inbox?thread=c1",
        },
      ],
      waiting_for_us_total: 4,
      waiting_for_other: [],
      waiting_for_other_total: 0,
    };
    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(CategoryDeskView, {
          summaries: SUMMARIES,
          activeCategory: "maintenance",
          desk,
          periodFilter: "all",
          onSelectPeriod: () => {},
          onSelectSort: () => {},
          onSelectUrgency: () => {},
          onLoadMoreRadar: () => {},
          onSelectCategory: () => {},
        })
      )
    );
    expect(html).toContain("Urgent + Latest");
    expect(html).toContain("Emergency");
    expect(html).toContain("Low");
    expect(html).not.toContain(">Priority<");
    expect(html).toContain("November 2026");
    expect(html).toContain("Year 2026");
    expect(html).toContain("1 of 4");
    expect(html).toContain("Load more commitments &amp; waits");
  });

  it("renders RemindersCard (monthly AWS/Gemini bills), BRIXX, Calendar, and UpcomingRent", () => {
    const reminders: DashboardReminder[] = [
      {
        id: "rem-1",
        title: "Pay AWS bill",
        due_date: "2026-12-05",
        amount_eur: 142.5,
        recurrence: "monthly",
        category: "bill",
        priority: "p2",
        overdue: false,
        due_today: true,
      },
    ];
    const remHtml = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(RemindersCard, {
          items: reminders,
          known: true,
          onAdd: async () => null,
          onComplete: async () => null,
          onSnooze: async () => true,
          onDelete: async () => true,
        })
      )
    );
    expect(remHtml).toContain("Reminders &amp; Monthly Bills");
    expect(remHtml).toContain("Pay AWS bill");
    expect(remHtml).toContain("Monthly");
    expect(remHtml).toContain("1 due");

    const brixxHtml = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(BrixxAttentionCard, {
          items: [
            {
              id: "t-1",
              kind: "ticket",
              title: "Boiler leak",
              detail: "BRIXX #12",
              unitLabel: "Singel 1",
              partyName: "Jan",
              urgent: true,
              ageDays: 3,
              href: "/maintenance",
              source: "brixx",
            },
          ],
          total: 1,
          urgentTotal: 1,
          onlyUrgent: false,
        })
      )
    );
    expect(brixxHtml).toContain("Maintenance tickets");
    expect(brixxHtml).toContain("Boiler leak");

    const billingItem: RentLedgerItem = {
      id: "b-1",
      invoiceNumber: "INV-2026-1201",
      tenantId: "ten-1",
      tenantName: "Bram Jansen",
      unitId: "u-1",
      unitLabel: "Herengracht 4-A",
      leaseId: "l-1",
      billingMonth: "2026-12",
      contractRentEur: 1850,
      amountPaidEur: 0,
      dueDate: "01-12-2026",
      status: "pending",
      overdueDays: 0,
      paymentMethod: "SEPA Direct Debit",
    };
    const upcomingHtml = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(UpcomingBillingsCard, {
          items: [billingItem],
          totalEur: 1850,
          totalCount: 1,
          known: true,
          dataAvailable: true,
        })
      )
    );
    expect(upcomingHtml).toContain("Upcoming Rent Due");
    expect(upcomingHtml).toContain("Bram Jansen");

    const calHtml = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(CalendarApprovalsCard, { initialEvents: [] })
      )
    );
    expect(calHtml).toContain("All visits approved and synced");
  });
});

describe("Inbox composer commitments", () => {
  it("the composer shows a collapsible commitments pill above Approve and opens its card when enabled", () => {
    const commitmentsHtml = renderToStaticMarkup(
      React.createElement(DraftCommitments, {
        commitments: ["Send mechanic Friday morning", "Cap invoice at €250"],
        defaultOpen: true,
      })
    );
    expect(commitmentsHtml).toContain("Send mechanic Friday morning");
    expect(commitmentsHtml).toContain("Cap invoice at €250");

    const composerHtml = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(Composer, {
          threadKey: "t-1",
          channel: "whatsapp",
          draftText: "Beste Jan, monteur komt vrijdag.",
          drafts: [
            {
              id: "wd1",
              version: 1,
              label: "Draft 1",
              text: "Beste Jan, monteur komt vrijdag.",
              tone: "direct",
              channel: "whatsapp",
              recipientType: "tenant",
              recipientName: "Jan",
              commitments: ["Monteur komt vrijdagochtend", "Kostenplafond €250"],
            },
          ],
        })
      )
    );

    const commitmentPos = composerHtml.indexOf("Commitments (2)");
    const approvePos = composerHtml.indexOf("Accept &amp; send");
    expect(commitmentPos).toBeGreaterThan(-1);
    expect(approvePos).toBeGreaterThan(commitmentPos);
  });
});

describe("Unresponsive radar offline behavior", () => {
  it("an offline radar shows the offline state, not demo rows", () => {
    const html = renderToStaticMarkup(
      React.createElement(UnresponsiveRadarCard, { items: [], isLive: false })
    );
    expect(html).toContain("Offline");
    expect(html).not.toContain("FastFix Loodgieters");
    expect(html).not.toContain("Anouk de Jong");
  });
});

describe("category desk load failure", () => {
  it("says it could not load instead of claiming nothing is waiting", () => {
    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(CategoryDeskView, {
          summaries: fallbackCategorySummaries(),
          activeCategory: "finance",
          desk: null,
          failed: true,
          onSelectCategory: () => {},
        })
      )
    );
    expect(html).toContain("Could not load");
    expect(html).not.toContain("Nothing waiting");
    expect(html).not.toContain("No open finance messages");
  });
});

describe("DashboardHeader priority brief", () => {
  it("prioritizes emergency and high urgency items in the Astra briefing card and places Breakdown after it", () => {
    const sections = [
      {
        category: "Backlog",
        headline: "4 older decisions waiting",
        details: "Open backlog to review.",
        urgency: "normal",
        href: "/inbox?tab=needs_you",
      },
      {
        category: "Needs Your Call",
        headline: "Reply · Smit & Partners",
        details: "Notary draft deed differs from memorandum.",
        urgency: "high",
        threadId: "case-2",
      },
      {
        category: "Urgent Triage",
        headline: "2 urgent items",
        details: "Leak at Kerkstraat 12-2.",
        urgency: "emergency",
        threadId: "case-1",
      },
      {
        category: "Follow-ups Due",
        headline: "Contractor follow-up",
        details: "Boiler quote check.",
        urgency: "high",
        threadId: "case-3",
      },
    ];

    const picked = pickPriorityBriefItems(sections, 3);
    expect(picked.map((s) => s.headline)).toEqual([
      "2 urgent items",
      "Reply · Smit & Partners",
      "Contractor follow-up",
    ]);

    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(DashboardHeader, {
          clientDay: "Friday 27 November 2026",
          syncedTime: "09:15",
          firstName: "Harjot",
          briefingKind: "daily",
          onChangeBriefingKind: () => {},
          briefingData: {
            headline: "Morning Pulse",
            summarySentence: "2 urgent items today.",
            sections,
          },
          countsKnown: true,
          needsYouCount: 8,
          urgentCount: 2,
          urgentHref: "/inbox?tab=needs_you&urgency=urgent",
          dueRemindersCount: 1,
          sentThisWeekKnown: true,
          sentThisWeekCount: 5,
        })
      )
    );

    const cardPos = html.indexOf('data-testid="astra-briefing-card"');
    const breakdownPos = html.indexOf("Breakdown");
    expect(cardPos).toBeGreaterThan(-1);
    expect(breakdownPos).toBeGreaterThan(cardPos);
    expect(html).toContain("Astra briefing");
    expect(html).toContain("2 urgent items");
    expect(html).toContain("Leak at Kerkstraat 12-2.");
    expect(html).not.toContain("4 older decisions waiting");
  });

  it("shows live action counts inside the brief card when no briefing sections exist", () => {
    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(DashboardHeader, {
          clientDay: "Friday 27 November 2026",
          syncedTime: null,
          firstName: "Harjot",
          briefingKind: "daily",
          onChangeBriefingKind: () => {},
          briefingData: null,
          countsKnown: true,
          needsYouCount: 3,
          urgentCount: 1,
          urgentHref: "/inbox?tab=needs_you&urgency=urgent",
          dueRemindersCount: 0,
          sentThisWeekKnown: false,
          sentThisWeekCount: 0,
        })
      )
    );

    expect(html).toContain('data-testid="astra-briefing-card"');
    expect(html).toContain("3 emails need reply");
    expect(html).not.toContain("Breakdown");
  });
});
