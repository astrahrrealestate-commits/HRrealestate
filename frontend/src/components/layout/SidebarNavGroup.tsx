"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";
import { groupHasActiveChild, isHrefActive, type NavBadgeKey, type NavGroupItem } from "@/lib/navigation";
import { NAV_ICON_MAP } from "@/components/layout/navIcons";

interface SidebarNavGroupProps {
  group: NavGroupItem;
  pathname: string;
  compact: boolean;
  isOpen: boolean;
  onToggleOpen: () => void;
  isFlyoutOpen: boolean;
  onToggleFlyout: () => void;
  onCloseFlyout: () => void;
  getBadge: (badgeKey?: NavBadgeKey) => string | undefined;
  t: (key: string, fallback?: string) => string;
}

/**
 * Collapsible sidebar section group.
 * Expands inline as an accordion when the sidebar is wide, and opens a positioned flyout menu when collapsed.
 */
export function SidebarNavGroup({
  group,
  pathname,
  compact,
  isOpen,
  onToggleOpen,
  isFlyoutOpen,
  onToggleFlyout,
  onCloseFlyout,
  getBadge,
  t,
}: SidebarNavGroupProps) {
  const GroupIcon = NAV_ICON_MAP[group.icon];
  const groupLabel = t(group.labelKey, group.defaultLabel);
  const hasActiveChild = groupHasActiveChild(group, pathname);
  const groupBadge = getBadge(group.badgeKey);
  const panelId = `sidebar-group-${group.id}`;

  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [flyoutTop, setFlyoutTop] = useState<number>(80);

  useEffect(() => {
    if (!compact || !isFlyoutOpen) return;

    const updatePosition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const estimatedHeight = group.items.length * 40 + 44;
      const maxTop = Math.max(12, window.innerHeight - estimatedHeight - 12);
      setFlyoutTop(Math.min(rect.top, maxTop));
    };

    updatePosition();

    function handleOutsideClick(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        onCloseFlyout();
      }
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onCloseFlyout();
        triggerRef.current?.focus();
      }
    }

    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleKeyDown);
    window.addEventListener("resize", updatePosition);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("resize", updatePosition);
    };
  }, [compact, isFlyoutOpen, group.items.length, onCloseFlyout]);

  if (compact) {
    return (
      <div ref={containerRef} className="relative">
        <button
          ref={triggerRef}
          type="button"
          onClick={onToggleFlyout}
          title={groupLabel}
          aria-label={groupLabel}
          aria-expanded={isFlyoutOpen}
          aria-haspopup="menu"
          className={cn(
            "w-full flex items-center justify-center min-h-[38px] px-2 rounded-xl transition-all relative group cursor-pointer border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
            hasActiveChild || isFlyoutOpen
              ? "bg-white/10 border-white/10 text-white shadow-xs"
              : "text-zinc-400 hover:text-white hover:bg-white/5 border-transparent",
          )}
        >
          <div className="relative">
            <GroupIcon
              className={cn(
                "w-4 h-4 flex-shrink-0 transition-colors",
                hasActiveChild || isFlyoutOpen ? "text-white" : "text-zinc-400 group-hover:text-white",
              )}
              strokeWidth={hasActiveChild ? 2 : 1.75}
            />
            {groupBadge !== undefined && (
              <span className="absolute -top-1 -right-1.5 w-2 h-2 rounded-full bg-[var(--accent)] ring-2 ring-[#0A1B2F]" />
            )}
          </div>
        </button>

        {isFlyoutOpen && (
          <div
            role="menu"
            aria-label={groupLabel}
            style={{ top: flyoutTop, left: 76 }}
            className="fixed w-56 p-1.5 rounded-xl bg-[#0E2138] border border-[#1E3A5F] shadow-2xl z-50 animate-in fade-in slide-in-from-left-2 duration-150"
          >
            <div className="px-2.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-400 border-b border-[#162B45] mb-1">
              {groupLabel}
            </div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const ItemIcon = NAV_ICON_MAP[item.icon];
                const isActive = isHrefActive(pathname, item.href);
                const label = t(item.labelKey, item.defaultLabel);
                const badge = getBadge(item.badgeKey);

                return (
                  <Link
                    key={item.id}
                    href={item.href}
                    role="menuitem"
                    aria-current={isActive ? "page" : undefined}
                    onClick={onCloseFlyout}
                    className={cn(
                      "flex items-center justify-between min-h-[34px] px-2.5 rounded-lg text-[13px] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
                      isActive
                        ? "bg-white/12 text-white font-medium"
                        : "text-zinc-300 hover:text-white hover:bg-white/5",
                    )}
                  >
                    <span className="flex items-center gap-2.5 min-w-0">
                      <ItemIcon className="w-3.5 h-3.5 shrink-0" strokeWidth={isActive ? 2 : 1.75} />
                      <span className="truncate">{label}</span>
                    </span>
                    {badge !== undefined && (
                      <span className="text-[11px] tabular-nums text-slate-300 font-medium">{badge}</span>
                    )}
                  </Link>
                );
              })}
            </div>
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-0.5">
      <button
        type="button"
        onClick={onToggleOpen}
        aria-expanded={isOpen}
        aria-controls={panelId}
        title={groupLabel}
        className={cn(
          "w-full flex items-center justify-between min-h-[38px] py-1.5 px-3 rounded-xl text-[13px] transition-all cursor-pointer group border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
          hasActiveChild && !isOpen
            ? "bg-white/10 border-white/10 text-white font-medium shadow-xs"
            : hasActiveChild
              ? "text-white font-medium border-transparent hover:bg-white/5"
              : "text-zinc-400 hover:text-white hover:bg-white/5 font-medium border-transparent",
        )}
      >
        <span className="flex items-center gap-2.5 min-w-0">
          <GroupIcon
            className={cn(
              "w-4 h-4 flex-shrink-0 transition-colors",
              hasActiveChild ? "text-white" : "text-zinc-400 group-hover:text-white",
            )}
            strokeWidth={hasActiveChild ? 2 : 1.75}
          />
          <span className="text-left leading-snug">{groupLabel}</span>
        </span>
        <span className="flex items-center gap-1.5 shrink-0 ml-1.5">
          {!isOpen && groupBadge !== undefined && (
            <span className="text-[11px] tabular-nums leading-none text-slate-300 font-medium">
              {groupBadge}
            </span>
          )}
          <ChevronDown
            className={cn(
              "w-3.5 h-3.5 text-slate-400 transition-transform duration-150",
              isOpen ? "rotate-180 text-slate-200" : "group-hover:text-slate-200",
            )}
          />
        </span>
      </button>

      {isOpen && (
        <div
          id={panelId}
          className="ml-4 pl-2.5 border-l border-[#1E3A5F] space-y-0.5 py-0.5"
        >
          {group.items.map((item) => {
            const ItemIcon = NAV_ICON_MAP[item.icon];
            const isActive = isHrefActive(pathname, item.href);
            const label = t(item.labelKey, item.defaultLabel);
            const badge = getBadge(item.badgeKey);

            return (
              <Link
                key={item.id}
                href={item.href}
                title={label}
                aria-current={isActive ? "page" : undefined}
                className={cn(
                  "flex items-center justify-between min-h-[34px] px-2.5 rounded-lg text-[13px] transition-all group/item border focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
                  isActive
                    ? "bg-white/10 border-white/10 text-white font-medium shadow-xs"
                    : "text-zinc-400 hover:text-white hover:bg-white/5 font-medium border-transparent",
                )}
              >
                <span className="flex items-center gap-2.5 min-w-0">
                  <ItemIcon
                    className={cn(
                      "w-3.5 h-3.5 flex-shrink-0 transition-colors",
                      isActive ? "text-white" : "text-zinc-400 group-hover/item:text-white",
                    )}
                    strokeWidth={isActive ? 2 : 1.75}
                  />
                  <span className="truncate">{label}</span>
                </span>
                {badge !== undefined && (
                  <span
                    className={cn(
                      "text-[11px] tabular-nums leading-none",
                      isActive ? "text-slate-200 font-medium" : "text-slate-400 group-hover/item:text-slate-300",
                    )}
                  >
                    {badge}
                  </span>
                )}
              </Link>
            );
          })}
        </div>
      )}
    </div>
  );
}
