import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { CategoryDeskData, CategorySummaryItem } from "@/lib/api";
import {
  extractPeriodYears,
  formatPeriodLabel,
  pickInitialCategory,
  tabDisplay, fallbackCategorySummaries } from "@/lib/categories";
import { CategoryTabs } from "@/components/today/CategoryTabs";
import { CategoryDeskView } from "@/components/today/CategoryDesk";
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
  it("selects the category with the most urgent actions on first load", () => {
    expect(pickInitialCategory(SUMMARIES)).toBe("finance");
  });

  it("keeps an empty category's tab without a count", () => {
    expect(tabDisplay(SUMMARIES[3])).toEqual({ label: "Business", count: null, hasUrgent: false });
    expect(tabDisplay(SUMMARIES[0])).toEqual({ label: "Maintenance", count: 4, hasUrgent: true });

    const html = renderToStaticMarkup(
      React.createElement(CategoryTabs, {
        summaries: SUMMARIES,
        activeCategory: "finance",
        onSelect: () => {},
      })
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
      React.createElement(CategoryDeskView, {
        summaries: SUMMARIES,
        activeCategory: "finance",
        desk,
        onSelectCategory: () => {},
        onAskAstra: () => {},
      })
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

  it("renders All tab (BRIXX & Calendar only), urgency filters, and Waiting split sections", () => {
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
      React.createElement(CategoryDeskView, {
        summaries: SUMMARIES,
        activeCategory: "finance",
        desk,
        urgencyFilter: "all",
        onSelectUrgency: () => {},
        onSelectCategory: () => {},
        onAskAstra: () => {},
        onChaseFollowup: () => {},
        allContent: React.createElement("div", null, "BRIXX & Calendar Only"),
        allCount: 3,
      })
    );
    expect(html).toContain('data-category="all"');
    expect(html).toContain("Emergency");
    expect(html).toContain("Urgent");
    expect(html).toContain("Commitments &amp; Chasing Radar");
    expect(html).toContain("Owed by Us");
    expect(html).toContain("Owed by Others");
    expect(html).toContain("1d overdue · Chase 1/2");
    expect(html).toContain("Draft chaser");
    expect(html).toContain("Send signed contract");
    expect(html).toContain("Contractor to send quote Friday");

    const allHtml = renderToStaticMarkup(
      React.createElement(CategoryDeskView, {
        summaries: SUMMARIES,
        activeCategory: "all",
        desk,
        onSelectCategory: () => {},
        allContent: React.createElement("div", null, "BRIXX & Calendar Only"),
        allCount: 3,
      })
    );
    expect(allHtml).toContain("BRIXX &amp; Calendar Only");
    expect(allHtml).not.toContain("Jansen Gerechtsdeurwaarders");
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
      React.createElement(CategoryDeskView, {
        summaries: fallbackCategorySummaries(),
        activeCategory: "finance",
        desk: null,
        failed: true,
        onSelectCategory: () => {},
      })
    );
    expect(html).toContain("Could not load");
    expect(html).not.toContain("Nothing waiting");
    expect(html).not.toContain("No open finance messages");
  });
});
