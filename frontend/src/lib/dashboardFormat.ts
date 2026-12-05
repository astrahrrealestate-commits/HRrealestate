import { formatClock, formatShortDate } from "@/lib/clock";
import type { AttentionItem, DashboardReminder, RentLedgerItem } from "@/lib/api";

/**
 * Formats an ISO date ("2026-12-01") into Amsterdam short date ("1 Dec").
 */
export function formatShortIsoDate(isoDate?: string | null): string | null {
  if (!isoDate) return null;
  const normalized = isoDate.length === 10 ? `${isoDate}T12:00:00Z` : isoDate;
  const parsed = new Date(normalized);
  if (Number.isNaN(parsed.getTime())) return null;
  return formatShortDate(parsed);
}

/**
 * Formats an ISO timestamp into the company's Amsterdam 24h clock ("14:02").
 */
export function formatSyncedTime(syncedAt?: string | null): string | null {
  if (!syncedAt) return null;
  const parsed = new Date(syncedAt);
  if (Number.isNaN(parsed.getTime())) return null;
  return formatClock(parsed);
}

/**
 * Parses DD-MM-YYYY or YYYY-MM-DD strings into sortable timestamps.
 */
function parseDueDateSortKey(dueDate: string): number {
  const ddmmyyyy = /^(\d{2})-(\d{2})-(\d{4})$/.exec(dueDate.trim());
  if (ddmmyyyy) {
    return Date.UTC(Number(ddmmyyyy[3]), Number(ddmmyyyy[2]) - 1, Number(ddmmyyyy[1]));
  }
  const parsed = Date.parse(dueDate);
  return Number.isNaN(parsed) ? Number.MAX_SAFE_INTEGER : parsed;
}

/**
 * Selects pending/partial upcoming rent invoices ordered earliest due date first.
 */
export function sortUpcomingBillings(
  items: readonly RentLedgerItem[],
  limit = 4
): RentLedgerItem[] {
  return items
    .filter((item) => item.status === "pending" || item.status === "partial")
    .slice()
    .sort((a, b) => parseDueDateSortKey(a.dueDate) - parseDueDateSortKey(b.dueDate))
    .slice(0, limit);
}

export interface GroupedBrixxAttention {
  tickets: AttentionItem[];
  leases: AttentionItem[];
  rent: AttentionItem[];
}

/**
 * Groups BRIXX attention items by domain kind without card-level filter pills.
 */
export function groupBrixxAttention(items: readonly AttentionItem[]): GroupedBrixxAttention {
  const tickets: AttentionItem[] = [];
  const leases: AttentionItem[] = [];
  const rent: AttentionItem[] = [];
  for (const item of items) {
    if (item.kind === "ticket") tickets.push(item);
    else if (item.kind === "lease") leases.push(item);
    else if (item.kind === "rent") rent.push(item);
  }
  return { tickets, leases, rent };
}

/**
 * Counts reminders that need attention now (overdue or due today).
 */
export function countDueReminders(items: readonly DashboardReminder[]): number {
  return items.filter((item) => item.overdue || item.due_today).length;
}

/**
 * Formats a reminder's due status concisely ("Overdue · 1 Dec", "Due today", "Due 10 Dec", or "No date").
 */
export function formatReminderDueLabel(item: DashboardReminder): string {
  const shortDate = formatShortIsoDate(item.due_date);
  if (item.overdue) {
    return shortDate ? `Overdue · ${shortDate}` : "Overdue";
  }
  if (item.due_today) {
    return "Due today";
  }
  return shortDate ? `Due ${shortDate}` : "No due date";
}

export interface BriefingSectionItem {
  category: string;
  headline: string;
  details: string;
  urgency: string;
  threadId?: string | null;
  href?: string | null;
  actionLabel?: string | null;
}

const URGENCY_RANK: Record<string, number> = {
  emergency: 0,
  high: 1,
  urgent: 1,
};

/**
 * Selects the top priority briefing items sorted by urgency while preserving section order.
 */
export function pickPriorityBriefItems(
  sections: readonly BriefingSectionItem[] | null | undefined,
  limit = 3
): BriefingSectionItem[] {
  if (!sections || sections.length === 0 || limit <= 0) return [];
  return sections
    .slice()
    .sort((a, b) => (URGENCY_RANK[a.urgency] ?? 2) - (URGENCY_RANK[b.urgency] ?? 2))
    .slice(0, limit);
}
