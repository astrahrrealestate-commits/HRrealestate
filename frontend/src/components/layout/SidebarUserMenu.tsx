"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { ChevronDown, LogOut, Settings, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";
import type { AuthUser } from "@/context/AuthContext";
import { useUserPreferences } from "@/lib/userPreferences";

interface SidebarUserMenuProps {
  user: AuthUser | null;
  isProfileLoading: boolean;
  compact: boolean;
  onLogout: () => Promise<void>;
  t: (key: string, fallback?: string) => string;
}

/** Accessible user profile trigger & popover menu anchored to the bottom of the sidebar. */
export function SidebarUserMenu({
  user,
  isProfileLoading,
  compact,
  onLogout,
  t,
}: SidebarUserMenuProps) {
  const [isOpen, setIsOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const userPrefs = useUserPreferences(user?.email);

  useEffect(() => {
    if (!isOpen) return;
    function handleOutsideClick(event: MouseEvent) {
      if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutsideClick);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);

  const displayName = userPrefs.displayName || user?.name || (isProfileLoading ? "" : "Harjot Singh");
  const displayEmail = user?.email || (isProfileLoading ? "" : "harjot@estateos.internal");
  const userInitials = displayName
    .split(/\s+/)
    .filter(Boolean)
    .map((n) => n[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div ref={menuRef} className="relative border-t border-[#162B45]">
      {isOpen && (
        <div
          role="menu"
          className={cn(
            "absolute p-2 rounded-xl bg-[#0E2138] border border-[#162B45] shadow-xl z-50 animate-in fade-in duration-150",
            compact
              ? "left-full bottom-2 ml-2 w-[232px] slide-in-from-left-2"
              : "bottom-full mb-2 left-2 right-2 slide-in-from-bottom-2",
          )}
        >
          <div className="px-2 py-1.5 border-b border-[#162B45] mb-1">
            <span className="text-xs font-semibold text-white block truncate">{displayName}</span>
            <span className="text-[11px] text-[#94a3b8] block truncate font-mono">{displayEmail}</span>
            <span className="inline-block mt-1 px-1.5 py-0.2 rounded text-[9.5px] uppercase font-bold tracking-wider bg-[#1a73e8]/20 text-[#60a5fa] border border-[#1a73e8]/30">
              {t(user?.role || "Owner")}
            </span>
          </div>
          <div className="py-1 border-b border-[#222830] mb-1 space-y-0.5">
            {user?.isAdmin && (
              <Link
                href="/admin"
                role="menuitem"
                onClick={() => setIsOpen(false)}
                className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs font-medium text-zinc-300 hover:text-white hover:bg-white/5 transition-colors"
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                <span>{t("admin.title", "Team & access control")}</span>
              </Link>
            )}
            <Link
              href="/settings"
              role="menuitem"
              onClick={() => setIsOpen(false)}
              className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs font-medium text-zinc-300 hover:text-white hover:bg-white/5 transition-colors"
            >
              <Settings className="w-3.5 h-3.5" />
              <span>{t("nav.settings", "Settings")}</span>
            </Link>
          </div>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setIsOpen(false);
              void onLogout();
            }}
            className="w-full flex items-center gap-2 px-2 py-1.5 rounded-lg text-xs font-medium text-rose-400 hover:text-rose-300 hover:bg-rose-950/40 transition-colors cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span>{t("nav.sign_out")}</span>
          </button>
        </div>
      )}

      <div className={cn(compact ? "p-2" : "p-2.5")}>
        <button
          type="button"
          onClick={() => setIsOpen((prev) => !prev)}
          aria-expanded={isOpen}
          aria-haspopup="menu"
          aria-label={displayName || "Account menu"}
          title={user?.isAdmin ? "Profile, team & access, sign out" : "Profile & sign out"}
          className={cn(
            "w-full flex items-center min-h-[40px] rounded-xl text-[13.5px] overflow-hidden bg-white/[0.03] hover:bg-white/[0.08] border border-transparent hover:border-white/10 transition-all cursor-pointer select-none text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#38bdf8]/70",
            compact ? "justify-center px-2 py-1" : "justify-between px-3 py-1.5 gap-2.5",
          )}
        >
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="w-8 h-8 rounded-full bg-[#162B45] border border-white/15 flex items-center justify-center text-[12px] font-bold text-white flex-shrink-0 overflow-hidden shadow-xs">
              {userPrefs.avatarDataUrl ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={userPrefs.avatarDataUrl}
                  alt={displayName}
                  className="w-full h-full object-cover"
                />
              ) : (
                userInitials
              )}
            </div>
            <div className={cn("flex-col min-w-0", compact ? "hidden" : "flex")}>
              <span className="text-[13.5px] font-medium text-white truncate leading-tight">
                {displayName}
              </span>
              <span className="text-[11px] text-slate-400 truncate leading-tight mt-0.5">
                {displayEmail}
              </span>
            </div>
          </div>
          <ChevronDown
            className={cn(
              "w-4 h-4 text-slate-400 flex-shrink-0 transition-transform",
              compact ? "hidden" : "block",
              isOpen && "rotate-180 text-white",
            )}
          />
        </button>
      </div>
    </div>
  );
}
