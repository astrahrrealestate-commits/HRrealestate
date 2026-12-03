"use client";

import React, { useState, useMemo, useEffect, Suspense, useCallback } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { TopCommandBar } from "@/components/layout/TopCommandBar";
import { MobileTabBar } from "@/components/layout/MobileTabBar";
import { Button } from "@/components/ui/Button";
import {
  Search,
  Check,
  ChevronDown,
  X,
  AlertTriangle,
  Clock,
  Calendar,
  Building,
  ChevronRight,
  ChevronUp,
  Download,
  TrendingUp,
  TrendingDown,
  BarChart3,
  Users,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { MoneyTransaction } from "@/data/moneyMockData";
import { TransactionDetailSheet } from "@/components/money/TransactionDetailSheet";
import { RentAnalyticsLineChart } from "@/components/money/RentAnalyticsLineChart";
import { AskEstateOSPanel } from "@/components/assistant/AskEstateOSPanel";
import { useSuperAgent } from "@/context/SuperAgentContext";
import { useLanguage } from "@/context/LanguageContext";
import {
  getRentLedger,
  getRentAnalytics,
  RentLedgerItem,
  RentAnalyticsResponse,
  HistoricalTrendPoint,
} from "@/lib/api";
import { useCachedState } from "@/hooks/useCachedState";

type LedgerTotals = {
  scheduled: number;
  collected: number;
  collectionRate: number;
  overdueThisMonth: number;
  arrearsEur: number;
  arrearsTenants: number;
};

type TenantRentTab = "all" | "paid" | "overdue" | "pending";
type ChartViewMode = "revenue" | "occupancy";

function formatMonthLabel(monthStr: string): string {
  if (!monthStr) return "…"; // the month is known once the server has answered
  try {
    const [year, m] = monthStr.split("-").map(Number);
    const date = new Date(year, m - 1, 1);
    return date.toLocaleDateString("en-US", { month: "long", year: "numeric" });
  } catch {
    return monthStr;
  }
}

function ledgerItemToTransaction(item: RentLedgerItem): MoneyTransaction {
  return {
    id: item.id,
    reference: item.invoiceNumber,
    type: "rent_receivable",
    category: "rent",
    description: `Monthly Rent — ${formatMonthLabel(item.billingMonth)}`,
    counterparty: item.tenantName,
    unitLabel: item.unitLabel,
    amountEur: item.contractRentEur,
    direction: "inflow",
    dueDate: item.dueDate,
    paidDate: item.paidAt || undefined,
    status: item.status === "paid" ? "paid" : item.status === "overdue" ? "overdue" : "pending",
    overdueDays: item.overdueDays,
    paymentMethod: item.paymentMethod as any,
    notes: item.notes || undefined,
    aiSuggestedAction: item.aiSuggestedAction || undefined,
    tenantPhone: item.tenantPhone || undefined,
    tenantEmail: item.tenantEmail || undefined,
    unitAddress: item.unitAddress || undefined,
  };
}

function findMatchingTransaction(
  allTx: MoneyTransaction[],
  invoiceQuery?: string | null,
  txQuery?: string | null,
  tenantQuery?: string | null
): MoneyTransaction | null {
  const q = (invoiceQuery || txQuery || tenantQuery || "").trim().toLowerCase();
  if (!q) return null;

  const exact = allTx.find(
    (t) =>
      t.reference.toLowerCase() === q ||
      t.id.toLowerCase() === q ||
      t.id.replace(/^tx-/, "").toLowerCase() === q
  );
  if (exact) return exact;

  const partial = allTx.find(
    (t) =>
      t.reference.toLowerCase().includes(q) ||
      t.counterparty.toLowerCase().includes(q) ||
      t.unitLabel.toLowerCase().includes(q)
  );
  if (partial) return partial;

  return null;
}

function MoneyContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const superAgent = useSuperAgent();
  const { t } = useLanguage();

  const invoiceParam = searchParams?.get("invoice") || "";
  const txParam = searchParams?.get("tx") || "";
  const tenantParam = searchParams?.get("tenant") || "";

  // Ledger & Analytics State
  // Every figure on the page belongs to one billing month. The ledger is cached together with the month and the totals
  // the server computed for it, so a revisit never labels one month's rows or figures as another's.
  const [ledger, setLedger] = useCachedState<{ month: string; items: RentLedgerItem[]; totals: LedgerTotals | null }>(
    "money.ledger.v2",
    { month: "", items: [], totals: null }
  );
  const ledgerItems = ledger.items;
  // null: the month the server opens on (this month's invoices); set once the owner picks another one
  const [chosenMonth, setChosenMonth] = useState<string | null>(null);
  const selectedMonth = chosenMonth ?? ledger.month;
  const [availableMonths, setAvailableMonths] = useCachedState<string[]>("money.months", []);
  const [isMonthDropdownOpen, setIsMonthDropdownOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<TenantRentTab>("all");
  const [chartView, setChartView] = useState<ChartViewMode>("revenue");
  const [timeHorizon, setTimeHorizon] = useState<"monthly" | "yearly">("monthly");
  const [isChartCollapsed, setIsChartCollapsed] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedTx, setSelectedTx] = useState<MoneyTransaction | null>(null);

  // Live Data State
  const [analytics, setAnalytics] = useCachedState<RentAnalyticsResponse | null>("money.analytics.v2", null);
  const [isLoading, setIsLoading] = useState(ledgerItems.length === 0);

  // Fetch Rent Analytics (trend, occupancy and month-over-month) for the month on screen
  const fetchAnalytics = useCallback(async (month: string | null) => {
    try {
      const data = await getRentAnalytics(month ?? undefined);
      if (data) {
        setAnalytics(data);
      }
    } catch (err) {
      console.warn("Failed to load rent analytics:", err);
    }
  }, [setAnalytics]);

  // Fetch Rent Ledger items for the month on screen (null: the month the server opens on)
  const fetchLedger = useCallback(async (month: string | null) => {
    setIsLoading(true);
    try {
      const res = await getRentLedger({ month: month ?? undefined });
      if (res) {
        setLedger({
          month: res.month,
          items: res.items,
          totals: {
            scheduled: res.totalScheduledEur,
            collected: res.totalCollectedEur,
            collectionRate: res.collectionRatePct,
            overdueThisMonth: res.overdueCount,
            arrearsEur: res.totalArrearsEur,
            arrearsTenants: res.arrearsTenantCount,
          },
        });
        if (res.availableMonths && res.availableMonths.length > 0) {
          setAvailableMonths(res.availableMonths);
        }
      }
    } catch (err) {
      console.warn("Failed to load rent ledger:", err);
    } finally {
      setIsLoading(false);
    }
  }, [setAvailableMonths, setLedger]);

  useEffect(() => {
    fetchAnalytics(chosenMonth);
    fetchLedger(chosenMonth);
  }, [chosenMonth, fetchAnalytics, fetchLedger]);

  // Map ledger items to standard MoneyTransaction models
  const allTransactions = useMemo<MoneyTransaction[]>(() => {
    return ledgerItems.map(ledgerItemToTransaction);
  }, [ledgerItems]);

  // The figures of the month on screen. The scheduled, collected and overdue amounts come from the ledger response of
  // that month; occupancy and month-over-month from the analytics of the same month (never another one's, never made up).
  const aggregates = useMemo(() => {
    let paidCount = 0;
    let pendingCount = 0;
    let overdueThisMonth = 0;
    allTransactions.forEach((tx) => {
      if (tx.status === "paid") paidCount += 1;
      else if (tx.status === "overdue") overdueThisMonth += 1;
      else pendingCount += 1;
    });
    const totals = ledger.totals;
    const month = analytics?.currentMonth?.billingMonth === selectedMonth ? analytics.currentMonth : null;
    const previous = month ? analytics?.previousMonth ?? null : null;
    return {
      totalScheduled: totals?.scheduled ?? 0,
      totalCollected: totals?.collected ?? 0,
      collectionRate: totals?.collectionRate ?? 0,
      // one figure of "overdue" on every screen: everything still owed on overdue invoices, all months
      overdueTotal: totals?.arrearsEur ?? 0,
      overdueCount: totals?.arrearsTenants ?? 0,
      overdueThisMonth,
      paidCount,
      pendingCount,
      occupiedUnits: month?.occupiedUnits ?? null,
      totalUnits: month?.totalUnits ?? null,
      occupancyRate: month?.occupancyRate ?? null,
      momChangePct: previous?.momChangePct ?? null,
      previousMonthCollected: previous?.totalCollected ?? null,
      previousRate: previous?.collectionRate ?? null,
      previousOccupancyRate: previous?.occupancyRate ?? null,
    };
  }, [allTransactions, analytics, ledger.totals, selectedMonth]);

  // Synchronize deep-link param on mount or URL change
  useEffect(() => {
    if (invoiceParam || txParam || tenantParam) {
      const matched = findMatchingTransaction(allTransactions, invoiceParam, txParam, tenantParam);
      if (matched) {
        setSelectedTx(matched);
        if (activeTab !== "all" && activeTab !== matched.status) {
          if (matched.status === "overdue" || matched.status === "paid" || matched.status === "pending") {
            setActiveTab(matched.status);
          }
        }
      }
    }
  }, [invoiceParam, txParam, tenantParam, allTransactions, activeTab]);

  // Listen for instant custom navigation events (handles same-page Super Agent clicks)
  useEffect(() => {
    const handleCustomNav = (e: Event) => {
      const customEvent = e as CustomEvent<{ url: string }>;
      const url = customEvent?.detail?.url;
      if (url && url.includes("/money")) {
        const invMatch = url.match(/[?&]invoice=([^&]+)/);
        const txMatch = url.match(/[?&]tx=([^&]+)/);
        const tenantMatch = url.match(/[?&]tenant=([^&]+)/);
        const inv = invMatch ? decodeURIComponent(invMatch[1]) : "";
        const tx = txMatch ? decodeURIComponent(txMatch[1]) : "";
        const tnt = tenantMatch ? decodeURIComponent(tenantMatch[1]) : "";
        const matched = findMatchingTransaction(allTransactions, inv, tx, tnt);
        if (matched) {
          setSelectedTx(matched);
          if (activeTab !== "all" && activeTab !== matched.status) {
            if (matched.status === "overdue" || matched.status === "paid" || matched.status === "pending") {
              setActiveTab(matched.status);
            }
          }
        }
      }
    };
    window.addEventListener("estateos:navigate", handleCustomNav);
    return () => window.removeEventListener("estateos:navigate", handleCustomNav);
  }, [allTransactions, activeTab]);

  useEffect(() => {
    superAgent.setCurrentPageName("Money");
    if (selectedTx) {
      superAgent.setSelectedContext(
        `Tenant Rent Item: ${selectedTx.reference} · ${selectedTx.counterparty} (€ ${selectedTx.amountEur}) [Status: ${selectedTx.status}, Due: ${selectedTx.dueDate}]`
      );
      superAgent.setActiveDrawerInfo({ title: selectedTx.reference, kind: "Invoice" });
    } else {
      superAgent.setSelectedContext(
        `Tenant Rent & Collections Ledger (${aggregates.overdueCount} overdue tenants totaling € ${aggregates.overdueTotal.toLocaleString("nl-NL")})`
      );
      superAgent.setActiveDrawerInfo(null);
    }
  }, [selectedTx, aggregates, superAgent]);

  // Filtered transactions for the tenant view
  const filteredTransactions = useMemo(() => {
    return allTransactions.filter((tx) => {
      if (activeTab === "paid" && tx.status !== "paid") return false;
      if (activeTab === "overdue" && tx.status !== "overdue") return false;
      if (activeTab === "pending" && tx.status !== "pending") return false;

      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchesRef = tx.reference.toLowerCase().includes(q);
        const matchesParty = tx.counterparty.toLowerCase().includes(q);
        const matchesUnit = tx.unitLabel.toLowerCase().includes(q);
        const matchesDesc = tx.description.toLowerCase().includes(q);
        if (!matchesRef && !matchesParty && !matchesUnit && !matchesDesc) return false;
      }

      return true;
    });
  }, [allTransactions, activeTab, searchQuery]);

  const handleRowClick = (tx: MoneyTransaction) => {
    setSelectedTx(tx);
    router.push(`/money?invoice=${encodeURIComponent(tx.reference)}`, { scroll: false });
  };

  const handleCloseSheet = () => {
    setSelectedTx(null);
    router.push("/money", { scroll: false });
  };

  const handleExportCSV = () => {
    const headers = "Invoice Number,Tenant Name,Unit,Contract Rent EUR,Status,Due Date,Settlement Date,Overdue Days,Payment Method\n";
    const rows = filteredTransactions
      .map(
        (t) =>
          `"${t.reference}","${t.counterparty}","${t.unitLabel}",${t.amountEur},"${t.status}","${t.dueDate}","${t.paidDate || ""}",${t.overdueDays || 0},"${t.paymentMethod}"`
      )
      .join("\n");
    const blob = new Blob([headers + rows], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `Tenant_Rent_Roll_${selectedMonth}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  };

  // Historical trend points (with revenue + occupancy)
  const trendPoints: HistoricalTrendPoint[] = useMemo(() => {
    if (analytics?.historicalTrend && analytics.historicalTrend.length > 0) {
      return analytics.historicalTrend;
    }
    return []; // no recorded months: an empty chart, never demo figures
  }, [analytics]);

  const maxTrendScheduled = useMemo(() => {
    return Math.max(...trendPoints.map((p) => p.scheduled), 170000);
  }, [trendPoints]);

  return (
    <div className="h-dvh bg-[#0A1B2F] flex font-sans antialiased text-[var(--ink)] overflow-hidden">

      {/* 2. Main Content Canvas */}
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden bg-[#0A1B2F]">
        <TopCommandBar pageTitle="Money" hideSearch={true} />

        {/* WORKSPACE ROW with 40% Super Agent */}
        <div className="flex-1 flex flex-row overflow-hidden min-h-0 w-full relative">
          <div className="flex-1 m-0 md:mr-[10px] md:mb-[10px] bg-white md:rounded-[14px] border border-[#27272a] shadow-[0_2px_8px_rgba(0,0,0,0.2)] flex flex-col overflow-hidden relative">

            {/* Scrollable Container */}
            <main className="flex-1 overflow-y-auto overflow-x-hidden p-4 sm:p-6 lg:p-8 space-y-6 max-w-6xl w-full mx-auto pb-[calc(5rem+env(safe-area-inset-bottom))] md:pb-12">

              {/* Header with Title and Month Dropdown */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <h1 className="font-heading font-semibold text-[22px] sm:text-[24px] text-[var(--ink)] tracking-tight">
                      {t("Tenant Rent & Collections Ledger")}
                    </h1>
                    <span className="px-2 py-0.5 rounded text-[11px] font-mono text-[var(--ink-2)] border border-[var(--line)] bg-[var(--selected)]/40">
                      {t("Live Mirror")}
                    </span>
                  </div>
                  <p className="text-xs text-[var(--ink-2)]">
                    {t("Real-time lease collection tracking, settled receipts, and tenant arrears management.")}
                  </p>
                  <div className="flex items-center gap-2 flex-wrap pt-1">
                    <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] text-[var(--ink-2)] border border-[var(--line)] bg-[var(--selected)]/40">
                      <span className="w-1.5 h-1.5 rounded-full bg-[var(--ink-3)]" />
                      <span>{t("Data mirrored from")} <strong className="font-semibold text-[var(--ink)]">BRIXX</strong></span>
                    </span>
                    <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] text-[var(--ink-2)] border border-[var(--line)] bg-[var(--selected)]/40">
                      <Clock className="w-3 h-3 text-[var(--ink-3)] shrink-0" />
                      <span><strong className="font-semibold text-[var(--ink)]">Exact Online:</strong> {t("Connection pending (Coming soon)")}</span>
                    </span>
                  </div>
                </div>

                {/* Top Action Bar: Month Selector & Export */}
                <div className="flex items-center gap-2">
                  {/* Month Selector Dropdown */}
                  <div className="relative">
                    <button
                      type="button"
                      onClick={() => setIsMonthDropdownOpen(!isMonthDropdownOpen)}
                      className="inline-flex items-center gap-2 px-3 py-1.5 rounded-md border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)]/40 text-xs font-medium text-[var(--ink)] transition-colors cursor-pointer shadow-2xs"
                    >
                      <Calendar className="w-3.5 h-3.5 text-[var(--ink-3)]" />
                      <span>{formatMonthLabel(selectedMonth)}</span>
                      <ChevronDown className="w-3.5 h-3.5 text-[var(--ink-3)]" />
                    </button>

                    {isMonthDropdownOpen && (
                      <>
                        <div
                          className="fixed inset-0 z-30"
                          onClick={() => setIsMonthDropdownOpen(false)}
                        />
                        <div className="absolute right-0 top-full mt-1.5 w-48 bg-[var(--pane)] border border-[var(--line)] rounded-lg shadow-xl z-40 p-1.5 text-xs animate-in fade-in zoom-in-95 duration-100">
                          <div className="px-2.5 py-1 text-[10px] font-semibold text-[var(--ink-3)] uppercase tracking-wider">
                            Billing Cycle
                          </div>
                          <div className="space-y-0.5">
                            {availableMonths.map((m) => (
                              <button
                                key={m}
                                type="button"
                                onClick={() => {
                                  setChosenMonth(m);
                                  setIsMonthDropdownOpen(false);
                                }}
                                className={cn(
                                  "w-full text-left px-2.5 py-1.5 rounded-md flex items-center justify-between transition-colors cursor-pointer",
                                  selectedMonth === m
                                    ? "bg-[var(--selected)] font-semibold text-[var(--ink)]"
                                    : "hover:bg-[var(--selected)]/40 text-[var(--ink-2)]"
                                )}
                              >
                                <span>{formatMonthLabel(m)}</span>
                                {selectedMonth === m && (
                                  <Check className="w-3.5 h-3.5 text-[var(--ink)]" />
                                )}
                              </button>
                            ))}
                          </div>
                        </div>
                      </>
                    )}
                  </div>

                  {/* Export CSV Button */}
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={handleExportCSV}
                    className="text-xs border border-[var(--line)] gap-1.5"
                    title={t("Export Rent Roll to CSV")}
                  >
                    <Download className="w-3.5 h-3.5 text-[var(--ink-3)]" />
                    <span className="hidden sm:inline">{t("Export CSV")}</span>
                  </Button>
                </div>
              </div>

              {/* KPI StatLine Cards: Quiet, monochrome, high-trust typography */}
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
                {/* 1. Scheduled Rent */}
                <div className="bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] p-4 shadow-2xs space-y-1">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block">
                    {t("Scheduled Rent")} ({trendPoints.find((p) => p.billingMonth === selectedMonth)?.month ?? ""})
                  </span>
                  <div className="text-xl sm:text-2xl font-mono font-semibold text-[var(--ink)] tracking-tight tabular-nums">
                    € {aggregates.totalScheduled.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}
                  </div>
                  <span className="text-[11px] text-[var(--ink-3)] block font-mono">
                    {aggregates.totalUnits ?? "—"} {t("portfolio units")}
                  </span>
                </div>

                {/* 2. Collected Rent */}
                <div className="bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] p-4 shadow-2xs space-y-1">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block">
                    {t("Collected Rent")}
                  </span>
                  <div className="text-xl sm:text-2xl font-mono font-semibold text-[var(--ink)] tracking-tight tabular-nums">
                    € {aggregates.totalCollected.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}
                  </div>
                  <span className="text-[11px] text-[var(--ink-2)] block font-mono">
                    {aggregates.collectionRate.toFixed(1)}% {t("collected on time")}
                  </span>
                </div>

                {/* 3. Overdue Arrears */}
                <div className="bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] p-4 shadow-2xs space-y-1">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block">
                    {t("Overdue Arrears")}
                  </span>
                  <div className="text-xl sm:text-2xl font-mono font-semibold text-[var(--ink)] tracking-tight tabular-nums">
                    € {aggregates.overdueTotal.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}
                  </div>
                  <span className="text-[11px] text-[var(--ink-2)] block font-mono">
                    {aggregates.overdueCount} {aggregates.overdueCount === 1 ? t("tenant") : t("tenants")} {t("in arrears")}
                    {" · "}{t("all months, BRIXX invoices")}
                  </span>
                </div>

                {/* 4. Occupancy / MoM Growth */}
                <div className="bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] p-4 shadow-2xs space-y-1">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block">
                    {t("Portfolio Occupancy")}
                  </span>
                  <div className="text-xl sm:text-2xl font-mono font-semibold text-[var(--ink)] tracking-tight flex items-center gap-1.5 tabular-nums">
                    <span>{aggregates.occupancyRate === null ? "—" : `${aggregates.occupancyRate.toFixed(1)}%`}</span>
                  </div>
                  <span className="text-[11px] text-[var(--ink-3)] block font-mono">
                    {aggregates.occupiedUnits ?? "—"} / {aggregates.totalUnits ?? "—"} {t("leased units")}
                  </span>
                </div>
              </div>

              {/* Dual Visual Trends: Monthly/Yearly Revenue Trend OR Portfolio Occupancy Trend */}
              <div className="bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] p-4 sm:p-5 shadow-2xs space-y-3.5 transition-all">

                {/* Chart Header + View Switchers + Minimize/Expand Button */}
                <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
                  <div>
                    <h3 className="text-[14px] font-semibold text-[var(--ink)] tracking-tight">
                      {chartView === "revenue"
                        ? timeHorizon === "yearly"
                          ? t("Annual Rent Revenue & Collection Comparison", "Annual Rent Revenue & Collection Comparison")
                          : t("Monthly Rent Revenue & Collection Trend (Last 6 Months)")
                        : timeHorizon === "yearly"
                          ? t("Annual Portfolio Occupancy Comparison", "Annual Portfolio Occupancy Comparison")
                          : t("Portfolio Occupancy Progression (Last 6 Months)")}
                    </h3>
                    <p className="text-xs text-[var(--ink-3)]">
                      {chartView === "revenue"
                        ? timeHorizon === "yearly"
                          ? t("Annual aggregate lease commitments against collected receipts.", "Annual aggregate lease commitments against collected receipts.")
                          : t("Comparing scheduled lease commitments against collected receipts. Click a bar to filter ledger.")
                        : t("Tracking occupied residential units over time.")}
                    </p>
                  </div>

                  {/* Switchers & Minimize Controls */}
                  <div className="flex items-center gap-2 flex-wrap self-start lg:self-auto">
                    {/* Time Horizon Switcher (Monthly vs Yearly) */}
                    <div className="inline-flex items-center p-0.5 bg-[var(--selected)]/60 rounded-md border border-[var(--line)] text-xs">
                      <button
                        type="button"
                        onClick={() => setTimeHorizon("monthly")}
                        className={cn(
                          "px-2.5 py-1 rounded text-xs font-medium transition-colors cursor-pointer",
                          timeHorizon === "monthly"
                            ? "bg-[var(--ink)] text-white shadow-xs font-semibold"
                            : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                        )}
                      >
                        {t("Monthly", "Monthly")}
                      </button>
                      <button
                        type="button"
                        onClick={() => setTimeHorizon("yearly")}
                        className={cn(
                          "px-2.5 py-1 rounded text-xs font-medium transition-colors cursor-pointer",
                          timeHorizon === "yearly"
                            ? "bg-[var(--ink)] text-white shadow-xs font-semibold"
                            : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                        )}
                      >
                        {t("Yearly", "Yearly")}
                      </button>
                    </div>

                    {/* Metric Switcher (Revenue vs Occupancy) */}
                    <div className="inline-flex items-center p-0.5 bg-[var(--selected)]/60 rounded-md border border-[var(--line)] text-xs">
                      <button
                        type="button"
                        onClick={() => setChartView("revenue")}
                        className={cn(
                          "inline-flex items-center gap-1.5 px-3 py-1 rounded text-xs font-medium transition-colors cursor-pointer",
                          chartView === "revenue"
                            ? "bg-[var(--ink)] text-white shadow-xs"
                            : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                        )}
                      >
                        <BarChart3 className="w-3.5 h-3.5" />
                        <span>{t("Revenue")}</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setChartView("occupancy")}
                        className={cn(
                          "inline-flex items-center gap-1.5 px-3 py-1 rounded text-xs font-medium transition-colors cursor-pointer",
                          chartView === "occupancy"
                            ? "bg-[var(--ink)] text-white shadow-xs"
                            : "text-[var(--ink-2)] hover:text-[var(--ink)]"
                        )}
                      >
                        <Users className="w-3.5 h-3.5" />
                        <span>{t("Occupancy")}</span>
                      </button>
                    </div>

                    {/* Minimize / Expand Toggle */}
                    <button
                      type="button"
                      onClick={() => setIsChartCollapsed((prev) => !prev)}
                      className="inline-flex items-center gap-1.5 h-[28px] px-2.5 rounded-md border border-[var(--line)] bg-[var(--bg)] hover:bg-[var(--selected)] text-xs font-medium text-[var(--ink-2)] hover:text-[var(--ink)] transition-colors cursor-pointer select-none"
                      title={isChartCollapsed ? t("Expand chart", "Expand chart") : t("Minimize chart", "Minimize chart")}
                    >
                      <span>{isChartCollapsed ? t("Expand", "Expand") : t("Minimize", "Minimize")}</span>
                      {isChartCollapsed ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
                    </button>
                  </div>
                </div>

                {/* Collapsed State Minimalist Summary Strip */}
                {isChartCollapsed ? (
                  <div
                    onClick={() => setIsChartCollapsed(false)}
                    className="flex flex-wrap items-center justify-between gap-3 px-3 py-2 bg-[var(--selected)]/40 rounded-md border border-[var(--line)] text-xs text-[var(--ink-2)] font-mono cursor-pointer hover:bg-[var(--selected)] transition-colors"
                  >
                    <span>{t("Scheduled Target")}: € {aggregates.totalScheduled.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}</span>
                    <span>{t("Settled Rent")}: € {aggregates.totalCollected.toLocaleString("nl-NL", { minimumFractionDigits: 2 })} ({aggregates.collectionRate.toFixed(1)}%)</span>
                    <span>{t("Overdue Arrears")}: € {aggregates.overdueTotal.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}</span>
                    <span>{t("Portfolio Occupancy")}: {aggregates.occupancyRate === null ? "—" : `${aggregates.occupancyRate.toFixed(1)}%`}</span>
                    <span className="text-xs text-[var(--ink-3)] font-sans underline">{t("Click to expand")}</span>
                  </div>
                ) : (
                  <>
                    {/* Chart Legend (Apex Line Chart - Monochrome & Understated) */}
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-mono text-[var(--ink-2)] border-b border-[var(--line)] pb-3">
                      <div className="flex items-center gap-4">
                        {chartView === "revenue" ? (
                          <>
                            <div className="flex items-center gap-2">
                              <span className="w-4 h-0.5 border-t border-dashed border-[#94A3B8]" />
                              <span>{t("Scheduled Target")}</span>
                            </div>
                            <div className="flex items-center gap-2">
                              <span className="w-4 h-0.5 bg-[#0A1B2F]" />
                              <span className="font-semibold text-[var(--ink)]">{t("Settled Rent")}</span>
                            </div>
                          </>
                        ) : (
                          <>
                            <div className="flex items-center gap-2">
                              <span className="w-4 h-0.5 bg-[#0A1B2F]" />
                              <span className="font-semibold text-[var(--ink)]">{t("Portfolio Occupancy Rate (%)")}</span>
                            </div>
                          </>
                        )}
                      </div>

                      <span className="text-[11px] text-[var(--ink-3)] hidden sm:inline">
                        {timeHorizon === "yearly" ? t("Annual breakdown") : t("Click node to select cycle")}
                      </span>
                    </div>

                    {/* Apex Line Graph */}
                    <div className="w-full pt-1">
                      <RentAnalyticsLineChart
                        trendPoints={trendPoints}
                        selectedMonth={selectedMonth}
                        onSelectMonth={setChosenMonth}
                        chartView={chartView}
                        timeHorizon={timeHorizon}
                      />
                    </div>
                  </>
                )}
              </div>

              {/* Controls Bar: Tenant Tabs + Search Input */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] p-3 shadow-2xs">

                {/* Strict Tenant Tabs (Monochrome styling) */}
                <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar text-xs">
                  <button
                    type="button"
                    onClick={() => setActiveTab("all")}
                    className={cn(
                      "px-3 py-1.5 rounded-md font-medium whitespace-nowrap transition-colors cursor-pointer",
                      activeTab === "all"
                        ? "bg-[var(--ink)] text-white font-semibold"
                        : "bg-[var(--bg)] text-[var(--ink-2)] hover:text-[var(--ink)] border border-[var(--line)]"
                    )}
                  >
                    {t("All Tenants")} ({allTransactions.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab("paid")}
                    className={cn(
                      "px-3 py-1.5 rounded-md font-medium whitespace-nowrap transition-colors cursor-pointer",
                      activeTab === "paid"
                        ? "bg-[var(--ink)] text-white font-semibold"
                        : "bg-[var(--bg)] text-[var(--ink-2)] hover:text-[var(--ink)] border border-[var(--line)]"
                    )}
                  >
                    {t("Settled / Paid")} ({aggregates.paidCount})
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab("overdue")}
                    className={cn(
                      "px-3 py-1.5 rounded-md font-medium whitespace-nowrap transition-colors cursor-pointer",
                      activeTab === "overdue"
                        ? "bg-[var(--ink)] text-white font-semibold"
                        : "bg-[var(--bg)] text-[var(--ink-2)] hover:text-[var(--ink)] border border-[var(--line)]"
                    )}
                  >
                    {t("Overdue Arrears")} ({aggregates.overdueThisMonth})
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveTab("pending")}
                    className={cn(
                      "px-3 py-1.5 rounded-md font-medium whitespace-nowrap transition-colors cursor-pointer",
                      activeTab === "pending"
                        ? "bg-[var(--ink)] text-white font-semibold"
                        : "bg-[var(--bg)] text-[var(--ink-2)] hover:text-[var(--ink)] border border-[var(--line)]"
                    )}
                  >
                    {t("Pending")} ({aggregates.pendingCount})
                  </button>
                </div>

                {/* Search Bar */}
                <div className="flex items-center gap-2">
                  <div className="relative flex-1 sm:w-64">
                    <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-[var(--ink-3)]" />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder={t("Search tenant, unit, invoice...")}
                      className="w-full pl-8 pr-3 py-1.5 text-xs bg-[var(--bg)] border border-[var(--line)] rounded-md text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:border-[var(--ink-2)]"
                    />
                    {searchQuery && (
                      <button
                        type="button"
                        onClick={() => setSearchQuery("")}
                        className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--ink-3)] hover:text-[var(--ink)]"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>

              </div>

              {/* DESKTOP TABLE VIEW (>= 768px): Quiet, restrained monochrome palette */}
              <div className="hidden md:block bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] overflow-hidden shadow-2xs">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-[var(--line)] bg-[var(--selected)]/20 text-[11px] font-mono uppercase tracking-wider text-[var(--ink-3)]">
                      <th className="py-3 px-4">{t("Status")}</th>
                      <th className="py-3 px-4">{t("Invoice Reference")}</th>
                      <th className="py-3 px-4">{t("Tenant & Unit")}</th>
                      <th className="py-3 px-4">{t("Contract Rent")}</th>
                      <th className="py-3 px-4">{t("Settlement / Due Date")}</th>
                      <th className="py-3 px-4 text-right">{t("Payment Channel")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--line)]/60 text-xs">
                    {filteredTransactions.map((tx) => {
                      const isOverdue = tx.status === "overdue";

                      return (
                        <tr
                          key={tx.id}
                          onClick={() => handleRowClick(tx)}
                          className="hover:bg-[var(--selected)]/30 transition-colors cursor-pointer h-14"
                        >
                          {/* Status Tag (Quiet, monochrome) */}
                          <td className="py-3 px-4">
                            {isOverdue ? (
                              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-mono font-medium text-[var(--ink)] bg-[var(--selected)] border border-[var(--line)]">
                                <span className="w-1.5 h-1.5 rounded-full bg-[var(--ink)]" />
                                <span>{tx.overdueDays}d {t("overdue")}</span>
                              </span>
                            ) : tx.status === "paid" ? (
                              <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-mono font-medium text-[var(--ink-2)] bg-[var(--selected)]/40 border border-[var(--line)]">
                                <Check className="w-3 h-3 text-[var(--ink-2)]" />
                                <span>{t("PAID")}</span>
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono text-[var(--ink-3)] bg-[var(--selected)]/20 border border-[var(--line)]">
                                <Clock className="w-3 h-3" />
                                <span>{t("Pending")}</span>
                              </span>
                            )}
                          </td>

                          {/* Invoice Reference */}
                          <td className="py-3 px-4">
                            <span className="font-mono text-[12px] font-medium text-[var(--ink)] block">
                              {tx.reference}
                            </span>
                            <span className="text-[11px] text-[var(--ink-3)] block truncate max-w-xs">
                              {tx.description}
                            </span>
                          </td>

                          {/* Tenant & Unit */}
                          <td className="py-3 px-4">
                            <span className="font-medium text-[13px] text-[var(--ink)] block">
                              {tx.counterparty}
                            </span>
                            <span className="text-[11px] text-[var(--ink-3)] block truncate max-w-xs">
                              {tx.unitLabel}
                            </span>
                          </td>

                          {/* Contract Rent Amount */}
                          <td className="py-3 px-4 font-mono font-semibold text-[14px] text-[var(--ink)] tabular-nums">
                            € {tx.amountEur.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}
                          </td>

                          {/* Settlement / Due Date */}
                          <td className="py-3 px-4">
                            {tx.paidDate ? (
                              <div>
                                <span className="font-mono text-[var(--ink)] font-medium block">
                                  {tx.paidDate}
                                </span>
                                <span className="text-[10px] text-[var(--ink-3)] block font-mono">
                                  {t("Due")} {tx.dueDate}
                                </span>
                              </div>
                            ) : (
                              <div>
                                <span className="font-mono text-[var(--ink)] font-medium block">
                                  {t("Due")} {tx.dueDate}
                                </span>
                                <span className="text-[10px] text-[var(--ink-3)] block font-mono">
                                  {tx.overdueDays} {t("days in arrears")}
                                </span>
                              </div>
                            )}
                          </td>

                          {/* Settlement Channel */}
                          <td className="py-3 px-4 text-right text-[11px] font-mono text-[var(--ink-2)]">
                            {tx.paymentMethod}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>

                {filteredTransactions.length === 0 && (
                  <div className="text-center py-16 text-[var(--ink-3)] text-xs">
                    {isLoading ? "Loading tenant rent ledger..." : "No tenant rent records match the filter criteria."}
                  </div>
                )}
              </div>

              {/* MOBILE ROWS LIST (< 768px) */}
              <div className="md:hidden divide-y divide-[var(--line)] bg-[var(--pane)] border border-[var(--line)] rounded-[var(--radius-pane)] overflow-hidden shadow-2xs">
                {filteredTransactions.map((tx) => {
                  const isOverdue = tx.status === "overdue";

                  return (
                    <button
                      key={tx.id}
                      type="button"
                      onClick={() => handleRowClick(tx)}
                      className="w-full text-left p-4 flex items-center justify-between hover:bg-[var(--selected)]/40 active:bg-[var(--selected)] transition-colors cursor-pointer min-h-[64px]"
                    >
                      <div className="min-w-0 flex-1 pr-3">
                        <div className="flex items-center justify-between">
                          <span className="font-medium text-[14px] text-[var(--ink)] truncate">
                            {tx.counterparty}
                          </span>
                          <span className="font-mono font-semibold text-[14px] text-[var(--ink)] tabular-nums shrink-0">
                            € {tx.amountEur.toLocaleString("nl-NL", { minimumFractionDigits: 2 })}
                          </span>
                        </div>

                        <div className="flex items-center justify-between text-xs text-[var(--ink-3)] mt-0.5">
                          <span className="truncate pr-2">
                            {tx.unitLabel} · {tx.reference}
                          </span>
                          {isOverdue ? (
                            <span className="text-[var(--ink)] font-mono shrink-0">
                              {tx.overdueDays}d {t("overdue")}
                            </span>
                          ) : tx.paidDate ? (
                            <span className="text-[var(--ink-2)] font-mono shrink-0">
                              {tx.paidDate}
                            </span>
                          ) : (
                            <span className="shrink-0 font-mono">{t("Due")} {tx.dueDate}</span>
                          )}
                        </div>
                      </div>

                      <ChevronRight className="w-4 h-4 text-[var(--ink-3)] shrink-0" />
                    </button>
                  );
                })}

                {filteredTransactions.length === 0 && (
                  <div className="text-center py-12 text-[var(--ink-3)] text-xs">
                    {isLoading ? t("Loading...") : t("No tenant rent records found.")}
                  </div>
                )}
              </div>

            </main>
          </div>

          {/* Ask EstateOS Side Panel (40% width on right side) */}
          <AskEstateOSPanel
            currentPageName="Money"
            selectedContext={
              selectedTx
                ? `Tenant Rent Item: ${selectedTx.reference} - ${selectedTx.counterparty} (€ ${selectedTx.amountEur})`
                : "Tenant Rent & Collections Ledger"
            }
          />
        </div>
      </div>

      {/* 3. Mobile Bottom Tab Bar */}
      <MobileTabBar />

      {/* 4. Transaction Detail in a Sheet */}
      <TransactionDetailSheet
        transaction={selectedTx}
        onClose={handleCloseSheet}
        onAction={(actionText) => {
          router.push(`/inbox?search=${encodeURIComponent(selectedTx?.counterparty || "")}`);
        }}
      />
    </div>
  );
}

export default function MoneyPage() {
  return (
    <Suspense fallback={<div className="p-8 text-sm text-[var(--ink-3)]">Loading Money...</div>}>
      <MoneyContent />
    </Suspense>
  );
}
