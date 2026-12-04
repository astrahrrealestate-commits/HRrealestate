import { describe, expect, it } from "vitest";
import {
  countDueReminders,
  formatReminderDueLabel,
  formatShortIsoDate,
  formatSyncedTime,
  groupBrixxAttention,
  sortUpcomingBillings,
} from "@/lib/dashboardFormat";
import type { AttentionItem, DashboardReminder, RentLedgerItem } from "@/lib/api";

const REMINDERS: DashboardReminder[] = [
  {
    id: "r-1",
    title: "Pay AWS bill",
    due_date: "2026-12-01",
    amount_eur: 142.5,
    recurrence: "monthly",
    category: "bill",
    priority: "p2",
    overdue: true,
    due_today: false,
  },
  {
    id: "r-2",
    title: "Pay Gemini API",
    due_date: "2026-12-04",
    amount_eur: 60,
    recurrence: "monthly",
    category: "bill",
    priority: "p2",
    overdue: false,
    due_today: true,
  },
  {
    id: "r-3",
    title: "Check VvE annual statement",
    due_date: "2026-12-18",
    amount_eur: null,
    recurrence: "none",
    category: "ops",
    priority: "p2",
    overdue: false,
    due_today: false,
  },
];

describe("dashboardFormat helpers", () => {
  it("counts overdue and due-today reminders and formats due labels", () => {
    expect(countDueReminders(REMINDERS)).toBe(2);
    expect(formatReminderDueLabel(REMINDERS[0])).toBe("Overdue · 1 Dec");
    expect(formatReminderDueLabel(REMINDERS[1])).toBe("Due today");
    expect(formatReminderDueLabel(REMINDERS[2])).toBe("Due 18 Dec");
    expect(
      formatReminderDueLabel({ ...REMINDERS[2], due_date: null })
    ).toBe("No due date");
  });

  it("filters pending/partial invoices and sorts earliest due date first", () => {
    const row = (id: string, status: RentLedgerItem["status"], dueDate: string): RentLedgerItem => ({
      id,
      invoiceNumber: `INV-${id}`,
      tenantId: "t1",
      tenantName: `Tenant ${id}`,
      unitId: "u1",
      unitLabel: `Unit ${id}`,
      leaseId: "l1",
      billingMonth: "2026-12",
      contractRentEur: 1500,
      amountPaidEur: 0,
      dueDate,
      status,
      overdueDays: 0,
      paymentMethod: "SEPA Direct Debit",
    });

    const sorted = sortUpcomingBillings([
      row("1", "paid", "01-12-2026"),
      row("2", "pending", "15-12-2026"),
      row("3", "partial", "05-12-2026"),
      row("4", "overdue", "01-11-2026"),
    ]);

    expect(sorted.map((r) => r.id)).toEqual(["3", "2"]);
  });

  it("groups BRIXX attention items by ticket, lease, and rent", () => {
    const items: AttentionItem[] = [
      {
        id: "t-1",
        kind: "ticket",
        title: "Boiler leak",
        detail: "BRIXX #1",
        unitLabel: "Singel 1",
        partyName: "Jan",
        urgent: true,
        ageDays: 2,
        href: "/maintenance",
        source: "brixx",
      },
      {
        id: "l-1",
        kind: "lease",
        title: "Lease ends",
        detail: "20d",
        unitLabel: "Singel 2",
        partyName: "Sanne",
        urgent: true,
        ageDays: 20,
        href: "/properties",
        source: "brixx",
      },
      {
        id: "r-1",
        kind: "rent",
        title: "€1,200 rent overdue",
        detail: "1 month",
        unitLabel: "Singel 3",
        partyName: "Piet",
        urgent: false,
        ageDays: 30,
        href: "/money",
        source: "brixx",
      },
    ];

    const grouped = groupBrixxAttention(items);
    expect(grouped.tickets).toHaveLength(1);
    expect(grouped.leases).toHaveLength(1);
    expect(grouped.rent).toHaveLength(1);
  });

  it("formats synced time and ISO dates in Amsterdam timezone", () => {
    expect(formatSyncedTime("2026-12-04T13:02:00Z")).toBe("14:02");
    expect(formatSyncedTime(null)).toBeNull();
    expect(formatShortIsoDate("2026-12-01")).toBe("1 Dec");
  });
});
