"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { FileEdit, Mail, PenSquare, RefreshCw, Search, Sparkles } from "lucide-react";
import { DraftEditorPane } from "@/components/inbox/DraftEditorPane";
import { DRAFTS_CHANGED_EVENT } from "@/components/compose/useComposeDraft";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { useCompose } from "@/context/ComposeContext";
import { useLanguage } from "@/context/LanguageContext";
import { fetchDrafts, syncGmailInbox, type DraftFilter, type DraftItem } from "@/lib/api";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 50;

function formatDraftTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

export default function DraftsPage() {
  const { t } = useLanguage();
  const [filter, setFilter] = useState<DraftFilter>("all");
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [items, setItems] = useState<DraftItem[]>([]);
  const [counts, setCounts] = useState({ all: 0, estateos: 0, gmail: 0 });
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [failed, setFailed] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const { openCompose } = useCompose();
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    const handle = setTimeout(() => setDebouncedQuery(query.trim()), 250);
    return () => clearTimeout(handle);
  }, [query]);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(null), 3200);
    return () => clearTimeout(timer);
  }, [toast]);

  const loadDrafts = useCallback(
    async (offset = 0, append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);
      setFailed(false);

      const res = await fetchDrafts({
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
          prev && res.items.some((item) => item.id === prev) ? prev : (res.items[0]?.id ?? null),
        );
      }
      setLoading(false);
      setLoadingMore(false);
    },
    [filter, debouncedQuery],
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      void loadDrafts(0, false);
    }, 0);
    return () => clearTimeout(timer);
  }, [loadDrafts]);

  // A compose window saved, sent or discarded a draft: refresh the list.
  useEffect(() => {
    const refresh = () => void loadDrafts(0, false);
    window.addEventListener(DRAFTS_CHANGED_EVENT, refresh);
    return () => window.removeEventListener(DRAFTS_CHANGED_EVENT, refresh);
  }, [loadDrafts]);

  const handleSync = async () => {
    if (syncing) return;
    setSyncing(true);
    try {
      await syncGmailInbox();
      await loadDrafts(0, false);
    } finally {
      setSyncing(false);
    }
  };

  const selected = useMemo(
    () => items.find((item) => item.id === selectedId) ?? null,
    [items, selectedId],
  );

  const filterTabs: { key: DraftFilter; label: string; count: number }[] = [
    { key: "all", label: t("All", "All"), count: counts.all },
    { key: "estateos", label: "EstateOS", count: counts.estateos },
    { key: "gmail", label: "Gmail", count: counts.gmail },
  ];

  return (
    <WorkspaceShell
      pageTitle={t("nav.drafts", "Drafts")}
      hideSearch
      onSyncMailbox={() => void handleSync()}
      isSyncing={syncing}
    >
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
                <FileEdit className="w-4 h-4 text-[var(--ink)] shrink-0" />
                <h1 className="text-[15px] font-semibold text-[var(--ink)] truncate">
                  {t("nav.drafts", "Drafts")}
                </h1>
              </div>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => openCompose()}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-[#0A1B2F] text-white text-[12px] font-medium hover:bg-[#102845] cursor-pointer"
                >
                  <PenSquare className="w-3.5 h-3.5" />
                  <span>New Draft</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleSync()}
                  disabled={syncing}
                  title="Refresh drafts"
                  className="p-1.5 rounded-lg border border-[var(--line)] text-[var(--ink-2)] hover:bg-[var(--surface-2)] disabled:opacity-60 cursor-pointer"
                >
                  <RefreshCw className={cn("w-3.5 h-3.5", syncing && "animate-spin")} />
                </button>
              </div>
            </div>

            <div className="relative">
              <Search className="w-3.5 h-3.5 text-[var(--ink-3)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search recipient, subject, or draft text..."
                className="w-full pl-8 pr-3 py-1.5 text-[13px] rounded-lg border border-[var(--line)] bg-[var(--bg)] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:ring-2 focus:ring-[#1a73e8]/20 focus:bg-[var(--surface)]"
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
                        ? "bg-[#0A1B2F] text-white dark:bg-[#1a73e8]"
                        : "bg-[var(--surface-2)] text-[var(--ink-2)] hover:opacity-85",
                    )}
                  >
                    <span>{tab.label}</span>
                    <span
                      className={cn(
                        "text-[11px] px-1.5 rounded-full tabular-nums",
                        active ? "bg-white/20 text-white" : "bg-[var(--surface)] text-[var(--ink-3)]",
                      )}
                    >
                      {tab.count}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex-1 overflow-y-auto divide-y divide-[var(--line)]">
            {loading ? (
              <div className="p-6 text-center text-[13px] text-[var(--ink-3)]">Loading drafts...</div>
            ) : failed ? (
              <div className="p-6 text-center space-y-2">
                <p className="text-[13px] text-rose-600">Could not load drafts.</p>
                <button
                  type="button"
                  onClick={() => void loadDrafts(0, false)}
                  className="px-3 py-1.5 rounded-lg bg-[#0A1B2F] text-white text-[12px] font-medium cursor-pointer"
                >
                  Retry
                </button>
              </div>
            ) : items.length === 0 ? (
              <div className="p-8 text-center space-y-1.5">
                <FileEdit className="w-7 h-7 mx-auto text-[var(--ink-3)]" />
                <p className="text-[13.5px] font-medium text-[var(--ink)]">No drafts found</p>
                <p className="text-[12px] text-[var(--ink-3)]">
                  {debouncedQuery
                    ? "Try clearing your search or switching filters."
                    : "Pending AI email drafts, saved compose drafts, and Gmail drafts appear here."}
                </p>
              </div>
            ) : (
              <>
                {items.map((item) => {
                  const active = item.id === selectedId;
                  const toLabel = item.to.length > 0 ? item.to.join(", ") : "(No recipient)";
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => setSelectedId(item.id)}
                      className={cn(
                        "w-full text-left px-3.5 py-3 transition-colors cursor-pointer space-y-1.5",
                        active
                          ? "bg-[var(--surface-2)] border-l-2 border-l-[#1a73e8]"
                          : "hover:bg-[var(--surface-2)]/70",
                      )}
                    >
                      <div className="flex items-center justify-between gap-2 min-w-0">
                        <span className="text-[13px] font-semibold text-[var(--ink)] truncate">
                          To: {toLabel}
                        </span>
                        <span className="text-[11px] text-[var(--ink-3)] shrink-0 tabular-nums">
                          {formatDraftTime(item.updatedAt)}
                        </span>
                      </div>
                      <div className="text-[12.5px] font-medium text-[var(--ink)] truncate">
                        {item.subject || "(No subject)"}
                      </div>
                      {item.snippet && (
                        <p className="text-[12px] text-[var(--ink-3)] line-clamp-1">{item.snippet}</p>
                      )}
                      <div className="pt-0.5 flex items-center justify-between gap-2">
                        {item.source === "estateos" ? (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-medium bg-blue-50 text-blue-700 border border-blue-200">
                            <Sparkles className="w-2.5 h-2.5" />
                            {item.kind === "compose" ? "EstateOS Compose" : "AI Reply Draft"}
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-medium bg-slate-100 text-slate-700 border border-slate-200">
                            <Mail className="w-2.5 h-2.5" />
                            Gmail Draft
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
                      onClick={() => void loadDrafts(items.length, true)}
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

        {/* Right detail / editor pane */}
        <section
          className={cn(
            "flex-1 min-w-0 flex-col bg-[var(--bg)]/50",
            selectedId ? "flex" : "hidden md:flex",
          )}
        >
          {selected ? (
            <DraftEditorPane
              key={selected.id}
              draft={selected}
              onBack={() => setSelectedId(null)}
              onToast={setToast}
              onUpdated={(updated) => {
                setItems((prev) => prev.map((it) => (it.id === updated.id ? updated : it)));
              }}
              onRemoved={(id, msg) => {
                setToast(msg);
                setItems((prev) => {
                  const next = prev.filter((it) => it.id !== id);
                  setSelectedId(next[0]?.id ?? null);
                  return next;
                });
                void loadDrafts(0, false);
              }}
            />
          ) : (
            <div className="flex-1 flex flex-col items-center justify-center gap-2 text-[var(--ink-3)] p-6 text-center">
              <FileEdit className="w-8 h-8" strokeWidth={1.5} />
              <span className="text-sm font-medium text-[var(--ink-2)]">
                Select a draft to review, edit, or send
              </span>
            </div>
          )}
        </section>
      </div>

    </WorkspaceShell>
  );
}
