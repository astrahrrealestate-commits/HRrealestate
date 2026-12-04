"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  LayoutGrid,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
} from "lucide-react";
import { ConnectionsModal } from "@/components/connections/ConnectionsModal";
import { SidebarNavGroup } from "@/components/layout/SidebarNavGroup";
import { SidebarUserMenu } from "@/components/layout/SidebarUserMenu";
import { NAV_ICON_MAP } from "@/components/layout/navIcons";
import { ResizeHandle } from "@/components/ui/ResizableSplit";
import { useAuth } from "@/context/AuthContext";
import { useCommandPalette } from "@/context/CommandPaletteContext";
import { useLanguage } from "@/context/LanguageContext";
import { useSidebar } from "@/context/SidebarContext";
import { useCachedState } from "@/hooks/useCachedState";
import { useChatUnread } from "@/hooks/useChatUnread";
import { usePolling } from "@/hooks/usePolling";
import { getInboxNeedsYouCount } from "@/lib/api";
import {
  SIDEBAR_NAV_ENTRIES,
  filterNavigationByAccess,
  groupHasActiveChild,
  isHrefActive,
  type NavBadgeKey,
} from "@/lib/navigation";
import { getPageNeedsYou, subscribeNeedsYou } from "@/lib/needsYou";
import { cn } from "@/lib/utils";

const GROUPS_STORAGE_KEY = "estateos_sidebar_groups";
const GROUPS_CHANGE_EVENT = "estateos-sidebar-groups-change";
const DEFAULT_GROUPS_JSON = JSON.stringify({ emails: true, properties_management: true });

function subscribeOpenGroups(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const handler = () => onStoreChange();
  window.addEventListener("storage", handler);
  window.addEventListener(GROUPS_CHANGE_EVENT, handler);
  return () => {
    window.removeEventListener("storage", handler);
    window.removeEventListener(GROUPS_CHANGE_EVENT, handler);
  };
}

function readOpenGroupsSnapshot(): string {
  try {
    return localStorage.getItem(GROUPS_STORAGE_KEY) || DEFAULT_GROUPS_JSON;
  } catch {
    return DEFAULT_GROUPS_JSON;
  }
}

function parseOpenGroups(snapshot: string): Record<string, boolean> {
  try {
    const parsed = JSON.parse(snapshot) as unknown;
    if (parsed && typeof parsed === "object") {
      return { emails: true, properties_management: true, ...(parsed as Record<string, boolean>) };
    }
  } catch {
    // Ignore malformed localStorage value
  }
  return { emails: true, properties_management: true };
}

export function Sidebar() {
  const pathname = usePathname() || "/";
  const [isConnectionsOpen, setIsConnectionsOpen] = useState(false);
  const [oauthDismissed, setOauthDismissed] = useState(false);
  const [manualClosedPath, setManualClosedPath] = useState<Record<string, string>>({});
  const [flyoutState, setFlyoutState] = useState<{ id: string; pathname: string } | null>(null);

  const hasOAuthReturnQuery = useSyncExternalStore(
    () => () => {},
    () => {
      const params = new URLSearchParams(window.location.search);
      return Boolean(
        params.get("connections") === "open" ||
          params.get("google_connected") ||
          params.get("google_error"),
      );
    },
    () => false,
  );
  const effectiveConnectionsOpen = isConnectionsOpen || (hasOAuthReturnQuery && !oauthDismissed);

  const openGroupsSnapshot = useSyncExternalStore(
    subscribeOpenGroups,
    readOpenGroupsSnapshot,
    () => DEFAULT_GROUPS_JSON,
  );
  const openGroups = useMemo(() => parseOpenGroups(openGroupsSnapshot), [openGroupsSnapshot]);

  const { user, logout, canAccess, isLoading: isProfileLoading } = useAuth();
  const { t } = useLanguage();
  const { openPalette } = useCommandPalette();
  const {
    isCollapsed,
    toggleSidebar,
    expandSidebar,
    collapseSidebar,
    sidebarWidth,
    setSidebarWidth,
    resetSidebarWidth,
  } = useSidebar();
  const compact = isCollapsed;
  const activeFlyoutId = compact && flyoutState?.pathname === pathname ? flyoutState.id : null;

  const [liveCount, setLiveCount] = useCachedState<number | null>("shell.needsYou", null);
  const chatUnread = useChatUnread();

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const refreshInboxCount = useCallback(async () => {
    const count = await getInboxNeedsYouCount();
    if (mountedRef.current && count !== null) {
      setLiveCount(count);
    }
  }, [setLiveCount]);

  usePolling(refreshInboxCount, 30000);

  const pageCount = useSyncExternalStore(subscribeNeedsYou, getPageNeedsYou, () => null);
  useEffect(() => {
    if (pageCount === null) void refreshInboxCount();
  }, [pageCount, refreshInboxCount]);

  const effectiveCount = pageCount ?? liveCount ?? 0;

  const getBadge = useCallback(
    (badgeKey?: NavBadgeKey): string | undefined => {
      if (badgeKey === "emails") return effectiveCount > 0 ? `(${effectiveCount})` : undefined;
      if (badgeKey === "chats") return chatUnread > 0 ? `(${chatUnread})` : undefined;
      return undefined;
    },
    [effectiveCount, chatUnread],
  );

  const toggleGroup = useCallback(
    (groupId: string, currentlyOpen: boolean, hasActiveChild: boolean) => {
      const nextOpen = !currentlyOpen;
      const nextGroups = { ...openGroups, [groupId]: nextOpen };
      try {
        localStorage.setItem(GROUPS_STORAGE_KEY, JSON.stringify(nextGroups));
        window.dispatchEvent(new Event(GROUPS_CHANGE_EVENT));
      } catch {}

      if (hasActiveChild) {
        setManualClosedPath((prev) => {
          const updated = { ...prev };
          if (nextOpen) delete updated[groupId];
          else updated[groupId] = pathname;
          return updated;
        });
      }
    },
    [openGroups, pathname],
  );

  const navigationEntries = useMemo(
    () => filterNavigationByAccess(SIDEBAR_NAV_ENTRIES, canAccess),
    [canAccess],
  );

  const isKnowledgeActive = isHrefActive(pathname, "/knowledge");
  const isSettingsActive = isHrefActive(pathname, "/settings");

  return (
    <aside
      style={{ width: compact ? 68 : sidebarWidth }}
      className="hidden md:flex flex-col justify-between select-none h-dvh overflow-visible flex-shrink-0 border-r border-[#162B45] bg-[#0A1B2F] transition-[width] duration-150 z-40 relative"
    >
      <ResizeHandle
        orientation="horizontal"
        ariaLabel="Resize navigation sidebar"
        className="absolute right-0 top-0 bottom-0"
        onDragDelta={(delta) => {
          if (compact && delta > 8) {
            expandSidebar();
            setSidebarWidth(180);
            return;
          }
          if (!compact) {
            const next = sidebarWidth + delta;
            if (next < 135) {
              collapseSidebar();
            } else {
              setSidebarWidth(next);
            }
          }
        }}
        onDoubleClick={() => {
          expandSidebar();
          resetSidebarWidth();
        }}
      />

      {/* Top Header, Quick Search & Main Navigation */}
      <div className="flex flex-col min-h-0 flex-1 overflow-hidden">
        {/* Brand Logo Header (h-[52px] aligned with TopCommandBar) */}
        <div
          className={cn(
            "h-[52px] shrink-0 flex items-center border-b border-[#162B45] transition-all",
            compact ? "px-0 justify-center" : "px-3 justify-between",
          )}
        >
          {compact ? (
            <button
              type="button"
              onClick={toggleSidebar}
              className="w-10 h-10 rounded-xl bg-white/[0.08] hover:bg-white/[0.14] border border-white/10 flex items-center justify-center transition-all cursor-pointer group shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70"
              title={`${t("nav.expand_sidebar", "Expand sidebar")} (Ctrl+B)`}
              aria-label={t("nav.expand_sidebar", "Expand sidebar")}
            >
              <Image
                src="/images/hr-realestate-mark.png"
                alt="HR Real Estate"
                width={28}
                height={28}
                className="w-6.5 h-6.5 object-contain group-hover:scale-110 transition-transform"
                priority
              />
            </button>
          ) : (
            <>
              <Link
                href="/"
                className="flex items-center gap-2.5 py-1 px-1.5 rounded-xl hover:bg-white/[0.06] transition-all group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70 min-w-0"
                title="HR Real Estate"
              >
                <Image
                  src="/images/hr-realestate-mark.png"
                  alt="HR Real Estate"
                  width={32}
                  height={32}
                  className="w-8 h-8 object-contain shrink-0 transition-transform group-hover:scale-105"
                  priority
                />
                <div className="w-[1.5px] h-4 bg-white/40 shrink-0" />
                <span className="font-heading font-bold text-[12.5px] tracking-[0.14em] text-white uppercase whitespace-nowrap select-none truncate">
                  REAL ESTATE
                </span>
              </Link>
              <button
                type="button"
                onClick={toggleSidebar}
                className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-white/10 transition-colors cursor-pointer shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70"
                title={`${t("nav.collapse_sidebar", "Collapse sidebar")} (Ctrl+B)`}
                aria-label={t("nav.collapse_sidebar", "Collapse sidebar")}
              >
                <PanelLeftClose className="w-4 h-4" strokeWidth={1.75} />
              </button>
            </>
          )}
        </div>

        {/* Quick Search & Compact Expand Trigger */}
        <div className={cn("shrink-0 space-y-1.5", compact ? "px-2 pt-2.5 pb-1" : "px-2.5 pt-2.5 pb-1")}>
          {compact && (
            <button
              type="button"
              onClick={toggleSidebar}
              title={`${t("nav.expand_sidebar", "Expand sidebar")} (Ctrl+B)`}
              aria-label={t("nav.expand_sidebar", "Expand sidebar")}
              className="w-full flex items-center justify-center min-h-[34px] rounded-xl text-slate-400 hover:text-white hover:bg-white/5 transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70"
            >
              <PanelLeftOpen className="w-4 h-4" strokeWidth={1.75} />
            </button>
          )}
          <button
            type="button"
            onClick={openPalette}
            title={`${t("nav.quick_search", "Search…")} (Ctrl+K)`}
            aria-label={`${t("nav.quick_search", "Search…")} (Ctrl+K)`}
            className={cn(
              "w-full flex items-center min-h-[36px] rounded-xl text-[13px] transition-all cursor-pointer border border-[#162B45] bg-[#10213B]/80 hover:bg-white/10 hover:border-white/15 text-slate-300 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
              compact ? "justify-center px-2" : "justify-between px-3",
            )}
          >
            <span className="flex items-center gap-2 min-w-0">
              <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" strokeWidth={2} />
              <span className={cn("truncate text-slate-400", compact ? "hidden" : "inline")}>
                {t("nav.quick_search", "Search…")}
              </span>
            </span>
            <kbd
              className={cn(
                "text-[10px] font-mono px-1.5 py-0.5 rounded bg-white/[0.06] border border-white/10 text-slate-400 shrink-0",
                compact ? "hidden" : "inline-flex",
              )}
            >
              ⌘K
            </kbd>
          </button>
        </div>

        {/* Section Label: WORKSPACE */}
        <div className={cn("px-3 pt-2.5 pb-1", compact ? "hidden" : "block")}>
          <span className="text-[10px] font-bold tracking-wider text-slate-400 uppercase">
            {t("nav.workspace")}
          </span>
        </div>

        {/* Main Navigation Items */}
        <nav
          aria-label="Main navigation"
          className={cn("space-y-1 flex-1 min-h-0 overflow-y-auto no-scrollbar", compact ? "p-2" : "px-2.5 pb-2.5 pt-1")}
        >
          {navigationEntries.map((entry) => {
            if (entry.kind === "group") {
              const hasActiveChild = groupHasActiveChild(entry, pathname);
              const isGroupOpen =
                (openGroups[entry.id] ?? true) ||
                (hasActiveChild && manualClosedPath[entry.id] !== pathname);

              return (
                <SidebarNavGroup
                  key={entry.id}
                  group={entry}
                  pathname={pathname}
                  compact={compact}
                  isOpen={isGroupOpen}
                  onToggleOpen={() => toggleGroup(entry.id, isGroupOpen, hasActiveChild)}
                  isFlyoutOpen={activeFlyoutId === entry.id}
                  onToggleFlyout={() =>
                    setFlyoutState((prev) =>
                      prev && prev.id === entry.id && prev.pathname === pathname
                        ? null
                        : { id: entry.id, pathname },
                    )
                  }
                  onCloseFlyout={() => setFlyoutState(null)}
                  getBadge={getBadge}
                  t={t}
                />
              );
            }

            const Icon = NAV_ICON_MAP[entry.icon];
            const isActive = isHrefActive(pathname, entry.href);
            const label = t(entry.labelKey, entry.defaultLabel);
            const badge = getBadge(entry.badgeKey);

            return (
              <Link
                key={entry.id}
                href={entry.href}
                title={label}
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "flex items-center min-h-[38px] rounded-xl text-[13.5px] transition-all relative group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
                  compact ? "justify-center px-2" : "justify-between px-3",
                  isActive
                    ? "bg-white/10 border border-white/10 text-white font-medium shadow-xs"
                    : "text-zinc-400 hover:text-white hover:bg-white/5 font-medium border border-transparent",
                )}
              >
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="relative">
                    <Icon
                      className={cn(
                        "w-4 h-4 flex-shrink-0 transition-colors",
                        isActive ? "text-white" : "text-zinc-400 group-hover:text-white",
                      )}
                      strokeWidth={isActive ? 2 : 1.75}
                    />
                    {badge !== undefined && compact && (
                      <span className="absolute -top-1 -right-1.5 w-2 h-2 rounded-full bg-[var(--accent)] ring-2 ring-[#0A1B2F]" />
                    )}
                  </div>
                  <span className={cn("truncate", compact ? "hidden" : "inline")}>{label}</span>
                </div>

                {badge !== undefined && (
                  <span
                    className={cn(
                      "text-[11px] tabular-nums leading-none",
                      compact ? "hidden" : "inline-flex",
                      isActive ? "text-slate-200 font-medium" : "text-slate-400 group-hover:text-slate-300",
                    )}
                  >
                    {badge}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>
      </div>

      {/* Bottom Section: Knowledge Base, Connections, Settings & User Profile */}
      <div className="border-t border-[#162B45] shrink-0">
        <div className={cn("space-y-1 overflow-hidden", compact ? "p-2" : "p-2.5")}>
          {canAccess("reports") && (
            <Link
              href="/knowledge"
              title={t("nav.knowledge_base", "Knowledge Base")}
              aria-current={isKnowledgeActive ? "page" : undefined}
              className={cn(
                "w-full flex items-center min-h-[38px] rounded-xl text-[13.5px] transition-colors gap-2.5 border font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
                isKnowledgeActive
                  ? "bg-white/10 border-white/10 text-white shadow-xs"
                  : "text-slate-400 hover:text-white hover:bg-white/5 border-transparent",
                compact ? "justify-center px-2" : "justify-start px-3",
              )}
            >
              <BookOpen
                className={cn(
                  "w-4 h-4 flex-shrink-0 transition-colors",
                  isKnowledgeActive ? "text-white" : "text-slate-400",
                )}
                strokeWidth={isKnowledgeActive ? 2 : 1.75}
              />
              <span className={cn("truncate", compact ? "hidden" : "inline")}>
                {t("nav.knowledge_base", "Knowledge Base")}
              </span>
            </Link>
          )}

          <button
            type="button"
            onClick={() => setIsConnectionsOpen(true)}
            title={t("nav.connections")}
            className={cn(
              "w-full flex items-center min-h-[38px] rounded-xl text-[13.5px] transition-colors relative group cursor-pointer text-slate-400 hover:text-white hover:bg-white/5 font-medium border border-transparent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
              compact ? "justify-center px-2" : "justify-between px-3",
            )}
          >
            <div className="flex items-center gap-2.5 min-w-0 relative">
              <LayoutGrid
                className="w-4 h-4 flex-shrink-0 text-slate-400 group-hover:text-white transition-colors"
                strokeWidth={1.75}
              />
              {compact && (
                <span className="absolute -top-0.5 -right-1 w-2 h-2 rounded-full bg-emerald-400 ring-2 ring-[#0A1B2F]" />
              )}
              <span className={cn("truncate", compact ? "hidden" : "inline")}>
                {t("nav.connections")}
              </span>
            </div>
            <span
              className={cn(
                "items-center gap-1.5 text-[10.5px] font-semibold text-emerald-400 bg-emerald-500/10 px-2 py-0.5 rounded-full border border-emerald-500/20",
                compact ? "hidden" : "inline-flex",
              )}
            >
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
              {t("nav.live")}
            </span>
          </button>

          {canAccess("settings") && (
            <Link
              href="/settings"
              title={t("nav.settings", "Settings")}
              aria-current={isSettingsActive ? "page" : undefined}
              className={cn(
                "w-full flex items-center min-h-[38px] rounded-xl text-[13.5px] transition-colors gap-2.5 border font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
                isSettingsActive
                  ? "bg-white/10 border-white/10 text-white shadow-xs"
                  : "text-slate-400 hover:text-white hover:bg-white/5 border-transparent",
                compact ? "justify-center px-2" : "justify-start px-3",
              )}
            >
              <Settings
                className={cn(
                  "w-4 h-4 flex-shrink-0 transition-colors",
                  isSettingsActive ? "text-white" : "text-slate-400",
                )}
                strokeWidth={isSettingsActive ? 2 : 1.75}
              />
              <span className={cn("truncate", compact ? "hidden" : "inline")}>
                {t("nav.settings", "Settings")}
              </span>
            </Link>
          )}
        </div>

        <SidebarUserMenu
          user={user}
          isProfileLoading={isProfileLoading}
          compact={compact}
          onLogout={logout}
          t={t}
        />
      </div>
      <ConnectionsModal
        isOpen={effectiveConnectionsOpen}
        onClose={() => {
          setIsConnectionsOpen(false);
          setOauthDismissed(true);
        }}
      />
    </aside>
  );
}
