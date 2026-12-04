"use client";

import React from "react";
import Link from "next/link";
import { Building2, CircleDollarSign, FileText, Wrench } from "lucide-react";
import { cn } from "@/lib/utils";
import type { AttentionItem } from "@/lib/api";
import { groupBrixxAttention } from "@/lib/dashboardFormat";
import { useLanguage } from "@/context/LanguageContext";

function age(item: AttentionItem): string {
  if (item.kind === "lease") return `in ${item.ageDays}d`;
  return item.kind === "rent" ? `${item.ageDays}d late` : `${item.ageDays}d open`;
}

const GROUP_LIMIT = 4;

/** What BRIXX holds for the owner, grouped by domain: Maintenance tickets, Leases ending, Rent arrears. */
export function BrixxAttentionCard({
  items,
  total,
  urgentTotal,
  onlyUrgent,
}: {
  items: AttentionItem[];
  total: number;
  urgentTotal: number;
  onlyUrgent: boolean;
}) {
  const { t } = useLanguage();
  const [expanded, setExpanded] = React.useState(false);

  const filtered = React.useMemo(
    () => (onlyUrgent ? items.filter((i) => i.urgent && i.kind !== "rent") : items),
    [items, onlyUrgent]
  );
  const grouped = React.useMemo(() => groupBrixxAttention(filtered), [filtered]);

  const sections = [
    { key: "tickets", title: t("today.brixx_tickets"), icon: Wrench, rows: grouped.tickets },
    { key: "leases", title: t("today.brixx_leases"), icon: FileText, rows: grouped.leases },
    { key: "rent", title: t("today.brixx_rent"), icon: CircleDollarSign, rows: grouped.rent },
  ].filter((sec) => sec.rows.length > 0);

  const displayedTotal = onlyUrgent ? urgentTotal : total;
  const hasCollapsedRows = sections.some((sec) => sec.rows.length > GROUP_LIMIT);

  return (
    <section
      data-testid="brixx-attention"
      className="bg-white border border-[var(--line)] rounded-xl overflow-hidden"
    >
      <div className="px-4 py-3 border-b border-[var(--line)]/70 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Building2 className="w-4 h-4 text-[var(--ink-3)] shrink-0 stroke-[1.5]" />
          <h3 className="text-[14px] font-semibold text-[var(--ink)] truncate">
            {t("today.brixx_title")}
          </h3>
        </div>
        <span className="text-xs font-mono tabular-nums text-[var(--ink-3)] shrink-0">
          {displayedTotal}
        </span>
      </div>

      {sections.length === 0 ? (
        <div className="px-4 py-4 text-[12.5px] text-[var(--ink-3)]">{t("today.brixx_empty")}</div>
      ) : (
        <div className="divide-y divide-[var(--line)]/70">
          {sections.map((section) => {
            const Icon = section.icon;
            const visibleRows = expanded ? section.rows : section.rows.slice(0, GROUP_LIMIT);
            return (
              <div key={section.key} className="px-4 py-3 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <Icon className="w-3.5 h-3.5 text-[var(--ink-3)] shrink-0 stroke-[1.5]" />
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] truncate">
                      {section.title}
                    </span>
                  </div>
                  <span className="text-[11px] font-mono tabular-nums text-[var(--ink-3)]">
                    {section.rows.length}
                  </span>
                </div>

                <ul className="divide-y divide-[var(--line)]/50">
                  {visibleRows.map((item) => {
                    const isRent = item.kind === "rent";
                    const isUrgent = item.urgent && !isRent;
                    return (
                      <li key={item.id} className="py-2 first:pt-0.5 last:pb-0.5 flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5 min-w-0">
                            {isUrgent && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wide bg-[var(--accent)]/10 text-[var(--accent-ink)] shrink-0">
                                Urgent
                              </span>
                            )}
                            {isRent && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-medium uppercase tracking-wide bg-[var(--selected)] text-[var(--ink-2)] shrink-0">
                                Unreconciled
                              </span>
                            )}
                            <span
                              className={cn(
                                "text-[13px] truncate",
                                isUrgent ? "font-semibold text-[var(--ink)]" : "font-medium text-[var(--ink)]"
                              )}
                            >
                              {isRent ? item.title.replace("rent overdue", "rent billed") : item.title}
                            </span>
                          </div>
                          <p className="text-[11.5px] text-[var(--ink-3)] truncate mt-0.5">
                            {[item.unitLabel, item.partyName, item.detail, isRent ? "Exact Online" : null]
                              .filter(Boolean)
                              .join(" · ")}
                          </p>
                        </div>

                        <div className="shrink-0 flex flex-col items-end gap-0.5">
                          <span className="text-[11px] font-mono tabular-nums text-[var(--ink-3)]">
                            {age(item)}
                          </span>
                          <Link
                            href={item.href}
                            className="text-[11.5px] font-medium text-[var(--accent-ink)] hover:underline"
                          >
                            {t("Open")}
                          </Link>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </div>
            );
          })}
        </div>
      )}

      {(hasCollapsedRows || grouped.rent.length > 0) && (
        <div className="px-4 py-2.5 border-t border-[var(--line)]/70 bg-[var(--bg)]/40 flex items-center justify-between text-xs">
          {hasCollapsedRows ? (
            <button
              type="button"
              onClick={() => setExpanded((prev) => !prev)}
              className="font-medium text-[var(--accent-ink)] hover:underline cursor-pointer"
            >
              {expanded ? "Show less" : `Show all (${filtered.length} items)`}
            </button>
          ) : (
            <span />
          )}
          {grouped.rent.length > 0 && (
            <Link
              href="/money"
              className="text-[var(--ink-2)] hover:text-[var(--ink)] hover:underline flex items-center gap-1"
            >
              <span>View rent in /money</span>
              <span aria-hidden="true">→</span>
            </Link>
          )}
        </div>
      )}
    </section>
  );
}
