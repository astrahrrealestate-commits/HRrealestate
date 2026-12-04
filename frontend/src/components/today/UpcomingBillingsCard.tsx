"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, CalendarClock, CheckCircle2 } from "lucide-react";
import type { RentLedgerItem } from "@/lib/api";
import { useLanguage } from "@/context/LanguageContext";
import { formatCurrency } from "@/lib/utils";

interface UpcomingBillingsCardProps {
  items: RentLedgerItem[];
  totalEur: number | null;
  totalCount: number;
  known: boolean;
  dataAvailable: boolean;
}

export function UpcomingBillingsCard({
  items,
  totalEur,
  totalCount,
  known,
  dataAvailable,
}: UpcomingBillingsCardProps) {
  const { t } = useLanguage();

  return (
    <section
      data-testid="upcoming-billings-card"
      className="bg-white border border-[var(--line)] rounded-xl overflow-hidden"
    >
      <div className="px-4 py-3 border-b border-[var(--line)]/70 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <CalendarClock className="w-4 h-4 text-[var(--ink-3)] shrink-0 stroke-[1.5]" />
          <h2 className="text-[14px] font-semibold text-[var(--ink)] truncate">
            {t("today.upcoming_title")}
          </h2>
        </div>
        {dataAvailable && totalEur !== null && (
          <span className="text-xs font-mono font-semibold tabular-nums text-[var(--ink)] shrink-0">
            {formatCurrency(totalEur)}
            {totalCount > 0 ? ` · ${totalCount}` : ""}
          </span>
        )}
      </div>

      {!known ? (
        <div className="p-4 space-y-2.5 animate-pulse" aria-busy="true">
          <div className="h-10 rounded-lg bg-[var(--selected)]" />
          <div className="h-10 rounded-lg bg-[var(--selected)]" />
          <div className="h-10 rounded-lg bg-[var(--selected)]" />
        </div>
      ) : !dataAvailable ? (
        <div className="px-4 py-5 text-[12.5px] text-[var(--ink-3)]">
          {t("today.kpi_rent_not_mirrored")}
        </div>
      ) : items.length === 0 ? (
        <div className="px-4 py-4 flex items-center gap-2.5 text-[12.5px] text-[var(--ink-3)]">
          <CheckCircle2 className="w-4 h-4 text-[var(--ink-3)] shrink-0 stroke-[1.5]" />
          <span>{t("today.upcoming_empty")}</span>
        </div>
      ) : (
        <ul className="divide-y divide-[var(--line)]/50">
          {items.map((item) => {
            const remaining = Math.max(0, item.contractRentEur - item.amountPaidEur);
            return (
              <li key={item.id}>
                <Link
                  href={`/money?invoice=${encodeURIComponent(item.invoiceNumber)}`}
                  className="px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-[var(--bg)]/60 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-[var(--ink)]"
                >
                  <div className="min-w-0">
                    <p className="text-[13px] font-medium text-[var(--ink)] truncate">
                      {item.tenantName}
                    </p>
                    <p className="text-[11.5px] text-[var(--ink-3)] truncate">
                      {[item.unitLabel, item.paymentMethod].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-[13px] font-semibold font-mono tabular-nums text-[var(--ink)]">
                      {formatCurrency(remaining)}
                    </p>
                    <p className="text-[11px] font-mono tabular-nums text-[var(--ink-3)]">
                      {t("today.kpi_due")} {item.dueDate}
                    </p>
                  </div>
                </Link>
              </li>
            );
          })}
        </ul>
      )}

      <div className="px-4 py-2.5 border-t border-[var(--line)]/70 bg-[var(--bg)]/40 flex items-center justify-end">
        <Link
          href="/money"
          className="inline-flex items-center gap-1 text-xs font-medium text-[var(--ink-2)] hover:text-[var(--ink)]"
        >
          <span>{t("today.upcoming_view_ledger")}</span>
          <ArrowRight className="w-3 h-3 stroke-[1.5]" />
        </Link>
      </div>
    </section>
  );
}
