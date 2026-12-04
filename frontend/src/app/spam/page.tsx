"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { RefreshCw, Search, ShieldAlert } from "lucide-react";
import { SpamReaderPane } from "@/components/inbox/SpamReaderPane";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { useLanguage } from "@/context/LanguageContext";
import { fetchSpamMessages, type SpamItem } from "@/lib/api";
import { cn } from "@/lib/utils";

function formatSpamTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export default function SpamPage() {
  const { t } = useLanguage();
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [items, setItems] = useState<SpamItem[]>([]);
  const [connected, setConnected] = useState(true);
  const [canModify, setCanModify] = useState(true);
  const [nextPageToken, setNextPageToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [failed, setFailed] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    const handle = setTimeout(() => setDebouncedQuery(query.trim()), 300);
    return () => clearTimeout(handle);
  }, [query]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3200);
    return () => clearTimeout(timer);
  }, [toast]);

  const loadSpam = useCallback(
    async (pageToken?: string, append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      setFailed(false);

      const res = await fetchSpamMessages({
        q: debouncedQuery || undefined,
        limit: 30,
        pageToken,
      });

      if (!res) {
        setFailed(true);
        setLoading(false);
        setLoadingMore(false);
        return;
      }

      setConnected(res.connected);
      setCanModify(res.canModify);
      setNextPageToken(res.nextPageToken);
      setItems((prev) => (append ? [...prev, ...res.items] : res.items));
      if (!append) {
        setSelectedId((prev) =>
          prev && res.items.some((item) => item.id === prev) ? prev : (res.items[0]?.id ?? null),
        );
      }
      setLoading(false);
      setLoadingMore(false);
    },
    [debouncedQuery],
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadSpam(undefined, false);
    }, 0);
    return () => clearTimeout(timer);
  }, [loadSpam]);

  const selected = useMemo(
    () => items.find((item) => item.id === selectedId) ?? null,
    [items, selectedId],
  );

  return (
    <WorkspaceShell pageTitle={t("nav.spam", "Spam")} hideSearch>
      <div className="flex-1 flex flex-row min-h-0 overflow-hidden pb-14 md:pb-0 relative">
        {toast && (
          <div className="fixed bottom-20 md:bottom-6 right-6 z-50 px-3.5 py-2 rounded-lg bg-[#0A1B2F] text-white text-[12.5px] font-medium shadow-lg">
            {toast}
          </div>
        )}

        {/* Left list pane */}
        <section
          className={cn(
            "w-full md:w-[300px] lg:w-[340px] md:min-w-[260px] shrink-0 border-r border-[var(--line)] flex flex-col min-h-0 bg-[var(--surface)]",
            selectedId ? "hidden md:flex" : "flex",
          )}
        >
          <div className="p-3.5 border-b border-[var(--line)] space-y-3 shrink-0">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <ShieldAlert className="w-4 h-4 text-amber-600 shrink-0" />
                <h1 className="text-[15px] font-semibold text-[var(--ink)] truncate">
                  {t("nav.spam", "Spam")}
                </h1>
              </div>
              <button
                type="button"
                onClick={() => void loadSpam(undefined, false)}
                disabled={loading}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-[var(--line)] text-[12px] font-medium text-[var(--ink-2)] hover:bg-[var(--surface-2)] disabled:opacity-60 cursor-pointer shrink-0"
              >
                <RefreshCw className={cn("w-3.5 h-3.5", loading && "animate-spin")} />
                <span>Refresh</span>
              </button>
            </div>

            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[var(--ink-3)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search spam sender or subject..."
                className="w-full pl-8 pr-3 py-1.5 text-[13px] rounded-lg border border-[var(--line)] bg-[var(--bg)] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:ring-2 focus:ring-[#1a73e8]/20 focus:bg-[var(--surface)]"
              />
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-[var(--line)]">
            {loading ? (
              <div className="p-6 text-center text-[13px] text-[var(--ink-3)]">
                Loading spam folder...
              </div>
            ) : failed ? (
              <div className="p-6 text-center space-y-2">
                <p className="text-[13px] text-rose-600">Could not load spam messages.</p>
                <button
                  type="button"
                  onClick={() => void loadSpam(undefined, false)}
                  className="px-3 py-1.5 rounded-lg bg-[#0A1B2F] text-white text-[12px] font-medium cursor-pointer"
                >
                  Retry
                </button>
              </div>
            ) : !connected ? (
              <div className="p-8 text-center space-y-3">
                <ShieldAlert className="w-7 h-7 mx-auto text-[var(--ink-3)]" />
                <div className="space-y-1">
                  <p className="text-[13.5px] font-medium text-[var(--ink)]">Gmail not connected</p>
                  <p className="text-[12px] text-[var(--ink-3)]">
                    Connect your Gmail account in Settings → Connections to review quarantined spam messages.
                  </p>
                </div>
                <Link
                  href="/settings?group=connections"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0A1B2F] hover:bg-[#102845] dark:bg-[#1a73e8] dark:hover:bg-[#1557b0] text-white text-[12px] font-medium transition-colors"
                >
                  Open Connections
                </Link>
              </div>
            ) : items.length === 0 ? (
              <div className="p-8 text-center space-y-1.5">
                <ShieldAlert className="w-7 h-7 mx-auto text-[var(--ink-3)]" />
                <p className="text-[13.5px] font-medium text-[var(--ink)]">Spam folder is empty</p>
                <p className="text-[12px] text-[var(--ink-3)]">
                  {debouncedQuery
                    ? "No spam messages match your search."
                    : "Filtered junk mail from Gmail will appear here."}
                </p>
              </div>
            ) : (
              <>
                {items.map((item) => {
                  const active = item.id === selectedId;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setSelectedId(item.id)}
                      className={cn(
                        "w-full text-left px-3.5 py-3 transition-colors cursor-pointer space-y-1",
                        active
                          ? "bg-[var(--surface-2)] border-l-2 border-l-amber-600"
                          : "hover:bg-[var(--surface-2)]/70",
                      )}
                    >
                      <div className="flex items-center justify-between gap-2 min-w-0">
                        <span className="text-[13px] font-semibold text-[var(--ink)] truncate">
                          {item.fromName || item.fromAddr}
                        </span>
                        <span className="text-[11px] text-[var(--ink-3)] shrink-0 tabular-nums">
                          {formatSpamTime(item.receivedAt)}
                        </span>
                      </div>
                      <div className="text-[12.5px] font-medium text-[var(--ink)] truncate">
                        {item.subject || "(No subject)"}
                      </div>
                      {item.snippet && (
                        <p className="text-[12px] text-[var(--ink-3)] line-clamp-1">{item.snippet}</p>
                      )}
                    </button>
                  );
                })}
                {nextPageToken && (
                  <div className="p-3 text-center">
                    <button
                      type="button"
                      onClick={() => void loadSpam(nextPageToken, true)}
                      disabled={loadingMore}
                      className="px-3 py-1.5 rounded-lg border border-[var(--line)] text-[12px] font-medium text-[var(--ink-2)] hover:bg-slate-50 cursor-pointer disabled:opacity-60"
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
            "flex-1 min-w-0 flex-col bg-[var(--bg)]/50",
            selectedId ? "flex" : "hidden md:flex",
          )}
        >
          {selected ? (
            <SpamReaderPane
              key={selected.id}
              item={selected}
              canModify={canModify}
              onBack={() => setSelectedId(null)}
              onResolved={(id, msg) => {
                setToast(msg);
                setItems((prev) => {
                  const next = prev.filter((it) => it.id !== id);
                  setSelectedId(next[0]?.id ?? null);
                  return next;
                });
              }}
            />
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center gap-2 text-[var(--ink-3)] p-6 text-center">
              <ShieldAlert className="w-8 h-8" strokeWidth={1.5} />
              <span className="text-sm font-medium text-[var(--ink-2)]">
                Select a spam message to inspect, rescue to Inbox, or move to Trash
              </span>
            </div>
          )}
        </section>
      </div>
    </WorkspaceShell>
  );
}
