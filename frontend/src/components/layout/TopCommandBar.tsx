"use client";

import React, { useRef, useEffect } from "react";
import Image from "next/image";
import { RotateCw } from "lucide-react";
import { cn } from "@/lib/utils";
import { useSuperAgent } from "@/context/SuperAgentContext";
import { useLanguage } from "@/context/LanguageContext";
import { useAuth } from "@/context/AuthContext";

interface TopCommandBarProps {
  onAskAgent?: () => void;
  onSyncMailbox?: () => void;
  isSyncing?: boolean;
  searchQuery?: string;
  onSearchChange?: (q: string) => void;
  pageTitle?: string;
  hideSearch?: boolean;
}

export function TopCommandBar({
  onAskAgent,
  onSyncMailbox,
  isSyncing = false,
  searchQuery,
  onSearchChange,
  pageTitle,
  hideSearch = false,
}: TopCommandBarProps) {
  const superAgent = useSuperAgent();
  const { t } = useLanguage();
  const { canUseAgent } = useAuth();
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (
        event.key === "/" &&
        !["INPUT", "TEXTAREA"].includes((event.target as HTMLElement)?.tagName)
      ) {
        if (!hideSearch && onSearchChange && searchInputRef.current) {
          event.preventDefault();
          searchInputRef.current.focus();
        }
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [hideSearch, onSearchChange]);

  const handleToggleAstra = () => {
    if (onAskAgent) {
      onAskAgent();
    } else {
      superAgent.toggleOpen();
    }
    if (!superAgent.isOpen) {
      window.dispatchEvent(new CustomEvent("estateos-focus-astra"));
    }
  };

  return (
    <header className="h-[58px] bg-[#0A1B2F] border-b border-[#162B45] px-4 sm:px-6 flex items-center justify-between sticky top-0 z-30 shrink-0">
      {/* Left: Clean Page Title */}
      <div className="flex items-center gap-2.5 text-xs min-w-0">
        {/* Mobile-only Brand Mark (only visible on mobile where the sidebar is hidden) */}
        <span className="md:hidden flex items-center gap-2 shrink-0">
          <Image
            src="/images/hr-realestate-mark.png"
            alt="HR Real Estate"
            width={22}
            height={22}
            className="w-5.5 h-5.5 object-contain shrink-0"
          />
          <span className="text-[#334b6b] shrink-0 font-light">/</span>
        </span>

        {/* Page Title */}
        <span className="text-white font-semibold tracking-tight truncate text-[14px]">
          {pageTitle ? t(pageTitle, pageTitle) : t("topbar.control_center")}
        </span>
      </div>

      {/* Right: Sync Mailbox + Circular Astra Character Button */}
      <div className="flex items-center gap-2.5 flex-shrink-0 ml-3">
        {onSyncMailbox && (
          <button
            type="button"
            onClick={onSyncMailbox}
            disabled={isSyncing}
            className="inline-flex items-center gap-1.5 h-[32px] px-2.5 sm:px-3 rounded-full text-xs font-semibold bg-white/10 hover:bg-white/15 text-white border border-[#162B45] transition-all cursor-pointer disabled:opacity-50 select-none"
            title={t("topbar.sync_tooltip")}
          >
            <RotateCw
              className={cn("w-3.5 h-3.5 text-zinc-300", isSyncing && "animate-spin text-[#1a73e8]")}
            />
            <span className="hidden sm:inline">
              {isSyncing ? t("topbar.syncing") : t("topbar.sync")}
            </span>
          </button>
        )}

        {canUseAgent && (
          <button
            type="button"
            onClick={handleToggleAstra}
            className={cn(
              "rounded-full flex items-center justify-center transition-all duration-200 cursor-pointer select-none shrink-0 bg-white border-2 overflow-hidden",
              superAgent.isOpen
                ? "w-[38px] h-[38px] p-0.5 border-[#FF7A14]/75 shadow-[0_0_10px_rgba(255,122,20,0.35)]"
                : "w-[46px] h-[46px] p-0.5 border-[#FF7A14] ring-2 ring-[#FF7A14]/35 shadow-[0_0_18px_rgba(255,122,20,0.55)] hover:scale-105 hover:shadow-[0_0_24px_rgba(255,122,20,0.7)]"
            )}
            title={superAgent.isOpen ? "Close Astra" : "Open Astra"}
            aria-label={superAgent.isOpen ? "Close Astra" : "Open Astra"}
          >
            <Image
              src="/astra-mascot.png"
              alt="Astra"
              width={40}
              height={40}
              className="w-full h-full rounded-full object-contain scale-110"
            />
          </button>
        )}
      </div>
    </header>
  );
}
