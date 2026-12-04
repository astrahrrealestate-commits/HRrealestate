"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ExternalLink,
  Mail,
  RefreshCw,
  Search,
  Send,
  Sparkles,
} from "lucide-react";
import { TopCommandBar } from "@/components/layout/TopCommandBar";
import { MobileTabBar } from "@/components/layout/MobileTabBar";
import { AskEstateOSPanel } from "@/components/assistant/AskEstateOSPanel";
import { useLanguage } from "@/context/LanguageContext";
import {
  fetchSentMail,
  syncGmailInbox,
  type SentMailFilter,
  type SentMailItem,
  type SentMailSource,
} from "@/lib/api";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 50;

function formatSentTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function formatFullSentTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function OriginBadge({ source }: { source: SentMailSource }) {
  if (source === "estateos") {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 text-emerald-700 border border-emerald-200 shrink-0">
        <Sparkles className="w-3 h-3" />
        Sent via EstateOS
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-100 text-slate-700 border border-slate-200 shrink-0">
      <Mail className="w-3 h-3" />
      Sent via Gmail
    </span>
  );
}

export default function SentMailPage() {
  const { t } = useLanguage();
  const [filter, setFilter] = useState<SentMailFilter>("all");
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [items, setItems] = useState<SentMailItem[]>([]);
  const [counts, setCounts] = useState({ all: 0, estateos: 0, gmail: 0 });
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [failed, setFailed] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  useEffect(() => {
    const handle = setTimeout(() => setDebouncedQuery(query.trim()), 250);
    return () => clearTimeout(handle);
  }, [query]);

  const loadSent = useCallback(
    async (offset = 0, append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      setFailed(false);

      const res = await fetchSentMail({
        source: filter,
        q: debouncedQuery || undefined,
        limit: PAGE_SIZE,
        offset,
      });

      if (!res) {
        setFailed(true);
        setLoading(false);
        setLoadingMore(false);
        return;
      }

      setCounts(res.counts);
      setHasMore(res.hasMore);
      setItems((prev) => (append ? [...prev, ...res.items] : res.items));
      if (!append) {
        setSelectedId((prev) =>
          prev && res.items.some((item) => item.id === prev) ? prev : (res.items[0]?.id ?? null)
        );
      }
      setLoading(false);
      setLoadingMore(false);
    },
    [filter, debouncedQuery]
  );

  useEffect(() => {
    void loadSent(0, false);
  }, [loadSent]);

  const handleSync = async () => {
    if (syncing) return;
    setSyncing(true);
    try {
      await syncGmailInbox();
      await loadSent(0, false);
    } finally {
      setSyncing(false);
    }
  };

  const selected = useMemo(
    () => items.find((item) => item.id === selectedId) ?? null,
    [items, selectedId]
  );

  const filterTabs: { key: SentMailFilter; label: string; count: number }[] = [
    { key: "all", label: "All", count: counts.all },
    { key: "estateos", label: "EstateOS", count: counts.estateos },
    { key: "gmail", label: "Gmail", count: counts.gmail },
  ];

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-[#0A1B2F] text-[var(--ink)] font-sans antialiased">
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden bg-[#0A1B2F]">
        <TopCommandBar pageTitle={t("nav.sent", "Sent")} hideSearch />
        <div className="flex-1 flex flex-row overflow-hidden min-h-0 w-full relative">
          <main className="flex-1 min-w-0 m-0 md:mr-[10px] md:mb-[10px] bg-white md:rounded-[14px] md:border md:border-[#27272a] md:shadow-[0_2px_8px_rgba(0,0,0,0.2)] flex flex-row overflow-hidden relative pb-14 md:pb-0">
            {/* Left list pane */}
            <section
              className={cn(
                "w-full md:w-[390px] md:min-w-[360px] shrink-0 border-r border-[var(--line)] flex flex-col min-h-0 bg-white",
                selectedId ? "hidden md:flex" : "flex"
              )}
            >
              {/* Header + Search + Filter tabs */}
              <div className="p-3.5 border-b border-[var(--line)] space-y-3 shrink-0">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2 min-w-0">
                    <Send className="w-4 h-4 text-[var(--ink)] shrink-0" />
                    <h1 className="text-[15px] font-semibold text-[var(--ink)] truncate">
                      {t("nav.sent", "Sent Mail")}
                    </h1>
                  </div>
                  <button
                    type="button"
                    onClick={handleSync}
                    disabled={syncing}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--line)] text-[12px] font-medium text-[var(--ink-2)] hover:bg-[var(--bg-subtle)] disabled:opacity-60 cursor-pointer shrink-0"
                  >
                    <RefreshCw className={cn("w-3.5 h-3.5", syncing && "animate-spin")} />
                    {syncing ? "Syncing..." : "Sync Gmail"}
                  </button>
                </div>

                <div className="relative">
                  <Search className="w-3.5 h-3.5 text-[var(--ink-3)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                  <input
                    type="search"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search recipient, subject, or message..."
                    className="w-full pl-8 pr-3 py-1.5 text-[13px] rounded-lg border border-[var(--line)] bg-[var(--bg-subtle)] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:ring-2 focus:ring-[#0A1B2F]/15 focus:bg-white"
                  />
                </div>

                <div className="flex items-center gap-1.5 flex-wrap">
                  {filterTabs.map((tab) => {
                    const active = filter === tab.key;
                    return (
                      <button
                        key={tab.key}
                        type="button"
                        onClick={() => setFilter(tab.key)}
                        className={cn(
                          "px-2.5 py-1 rounded-full text-[12px] font-medium transition-colors cursor-pointer inline-flex items-center gap-1.5",
                          active
                            ? "bg-[#0A1B2F] text-white"
                            : "bg-[var(--bg-subtle)] text-[var(--ink-2)] hover:bg-slate-200/70"
                        )}
                      >
                        <span>{tab.label}</span>
                        <span
                          className={cn(
                            "text-[11px] px-1.5 py-0.2 rounded-full",
                            active ? "bg-white/20 text-white" : "bg-white text-[var(--ink-3)]"
                          )}
                        >
                          {tab.count}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* List body */}
              <div className="flex-1 overflow-y-auto divide-y divide-[var(--line)]">
                {loading ? (
                  <div className="p-6 text-center text-[13px] text-[var(--ink-3)]">
                    Loading sent emails...
                  </div>
                ) : failed ? (
                  <div className="p-6 text-center space-y-2">
                    <p className="text-[13px] text-rose-600">Could not load sent emails.</p>
                    <button
                      type="button"
                      onClick={() => void loadSent(0, false)}
                      className="px-3 py-1.5 rounded-lg bg-[#0A1B2F] text-white text-[12px] font-medium cursor-pointer"
                    >
                      Retry
                    </button>
                  </div>
                ) : items.length === 0 ? (
                  <div className="p-8 text-center space-y-1.5">
                    <Send className="w-7 h-7 mx-auto text-[var(--ink-3)]" />
                    <p className="text-[13.5px] font-medium text-[var(--ink)]">No sent emails found</p>
                    <p className="text-[12px] text-[var(--ink-3)]">
                      {debouncedQuery
                        ? "Try clearing your search or switching filters."
                        : "Sent emails synced from Gmail and EstateOS will appear here."}
                    </p>
                  </div>
                ) : (
                  <>
                    {items.map((item) => {
                      const active = item.id === selectedId;
                      const recipientsLabel = item.to.length > 0 ? item.to.join(", ") : "(No recipient)";
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => setSelectedId(item.id)}
                          className={cn(
                            "w-full text-left px-3.5 py-3 transition-colors cursor-pointer space-y-1.5",
                            active ? "bg-slate-50 border-l-2 border-l-[#0A1B2F]" : "hover:bg-slate-50/70"
                          )}
                        >
                          <div className="flex items-center justify-between gap-2 min-w-0">
                            <span className="text-[13px] font-semibold text-[var(--ink)] truncate">
                              To: {recipientsLabel}
                            </span>
                            <span className="text-[11px] text-[var(--ink-3)] shrink-0 tabular-nums">
                              {formatSentTime(item.sentAt)}
                            </span>
                          </div>

                          <div className="text-[12.5px] font-medium text-[var(--ink)] truncate">
                            {item.subject || "(No subject)"}
                          </div>

                          {item.snippet && (
                            <p className="text-[12px] text-[var(--ink-3)] line-clamp-1">{item.snippet}</p>
                          )}

                          <div className="pt-0.5 flex items-center justify-between gap-2">
                            <OriginBadge source={item.source} />
                            {item.cc.length > 0 && (
                              <span className="text-[11px] text-[var(--ink-3)] truncate">
                                Cc: {item.cc.length}
                              </span>
                            )}
                          </div>
                        </button>
                      );
                    })}
                    {hasMore && (
                      <div className="p-3 text-center">
                        <button
                          type="button"
                          onClick={() => void loadSent(items.length, true)}
                          disabled={loadingMore}
                          className="px-3 py-1.5 rounded-lg border border-[var(--line)] text-[12px] font-medium text-[var(--ink-2)] hover:bg-[var(--bg-subtle)] cursor-pointer disabled:opacity-60"
                        >
                          {loadingMore ? "Loading..." : "Load more"}
                        </button>
                      </div>
                    )}
                  </>
                )}
              </div>
            </section>

            {/* Right detail pane */}
            <section
              className={cn(
                "flex-1 min-w-0 flex flex-col min-h-0 bg-white",
                selectedId ? "flex" : "hidden md:flex"
              )}
            >
              {selected ? (
                <>
                  <div className="px-4 md:px-6 py-4 border-b border-[var(--line)] space-y-3 shrink-0">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex items-start gap-2 min-w-0">
                        <button
                          type="button"
                          onClick={() => setSelectedId(null)}
                          className="md:hidden mt-0.5 p-1.5 -ml-1.5 rounded-lg hover:bg-[var(--bg-subtle)] text-[var(--ink-2)] cursor-pointer shrink-0"
                          aria-label="Back to Sent Mail"
                        >
                          <ArrowLeft className="w-4 h-4" />
                        </button>
                        <div className="min-w-0 space-y-1.5">
                          <div className="flex items-center gap-2 flex-wrap">
                            <OriginBadge source={selected.source} />
                            <span className="text-[12px] text-[var(--ink-3)]">
                              {formatFullSentTime(selected.sentAt)}
                            </span>
                          </div>
                          <h2 className="text-[17px] font-semibold text-[var(--ink)] break-words">
                            {selected.subject || "(No subject)"}
                          </h2>
                        </div>
                      </div>

                      <div className="flex items-center gap-2 shrink-0 flex-wrap justify-end">
                        {selected.caseId && (
                          <Link
                            href={`/inbox?thread=${encodeURIComponent(selected.caseId)}`}
                            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0A1B2F] text-white text-[12px] font-medium hover:bg-[#132C4B]"
                          >
                            Open Thread
                          </Link>
                        )}
                        <a
                          href={`https://mail.google.com/mail/#all/${encodeURIComponent(
                            selected.threadRef || selected.providerMsgId
                          )}`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--line)] text-[12px] font-medium text-[var(--ink-2)] hover:bg-[var(--bg-subtle)]"
                        >
                          <span>Gmail</span>
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      </div>
                    </div>

                    <div className="text-[12.5px] text-[var(--ink-2)] space-y-1 bg-[var(--bg-subtle)] rounded-lg p-3 border border-[var(--line)]">
                      <div className="break-all">
                        <span className="font-medium text-[var(--ink)]">From: </span>
                        {selected.fromAddr}
                      </div>
                      <div className="break-all">
                        <span className="font-medium text-[var(--ink)]">To: </span>
                        {selected.to.length > 0 ? selected.to.join(", ") : "—"}
                      </div>
                      {selected.cc.length > 0 && (
                        <div className="break-all">
                          <span className="font-medium text-[var(--ink)]">Cc: </span>
                          {selected.cc.join(", ")}
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex-1 overflow-y-auto p-4 md:p-6">
                    {selected.bodyHtml ? (
                      <div
                        className="prose prose-sm max-w-none text-[13.5px] text-[var(--ink)] leading-relaxed break-words"
                        dangerouslySetInnerHTML={{ __html: selected.bodyHtml }}
                      />
                    ) : (
                      <div className="text-[13.5px] text-[var(--ink)] leading-relaxed whitespace-pre-wrap break-words">
                        {selected.body || "(Empty message body)"}
                      </div>
                    )}
                  </div>
                </>
              ) : (
                <div className="flex-1 flex flex-col items-center justify-center p-8 text-center text-[var(--ink-3)]">
                  <Send className="w-8 h-8 mb-2 opacity-60" />
                  <p className="text-[13.5px] font-medium text-[var(--ink-2)]">Select a sent email</p>
                  <p className="text-[12px] mt-1">
                    Choose an item on the left to inspect recipients, content, and whether it was sent via EstateOS or Gmail.
                  </p>
                </div>
              )}
            </section>
          </main>
          <AskEstateOSPanel
            currentPageName="Sent"
            selectedContext={selected ? selected.subject || selected.to?.[0] || "Sent email" : undefined}
          />
        </div>
      </div>
      <MobileTabBar />
    </div>
  );
}
