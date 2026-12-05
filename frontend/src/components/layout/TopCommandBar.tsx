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
              "flex items-center justify-center transition-all duration-200 cursor-pointer select-none shrink-0 overflow-hidden",
              superAgent.isOpen
                ? "w-[38px] h-[38px] p-0.5 rounded-full bg-white border-2 border-[#FF7A14]/75 shadow-[0_0_10px_rgba(255,122,20,0.35)]"
                : "h-[38px] pl-1 pr-3.5 gap-2 rounded-full bg-white/10 hover:bg-white/15 text-white border border-[#FF7A14]/80 shadow-[0_0_14px_rgba(255,122,20,0.35)] hover:shadow-[0_0_20px_rgba(255,122,20,0.55)]"
            )}
            title={superAgent.isOpen ? "Close Astra" : t("agent.ask_placeholder", "Ask Astra")}
            aria-label={superAgent.isOpen ? "Close Astra" : t("agent.ask_placeholder", "Ask Astra")}
          >
            {superAgent.isOpen ? (
              <Image
                src="/astra-head.png"
                alt="Astra"
                width={36}
                height={36}
                className="w-full h-full rounded-full object-contain scale-105"
              />
            ) : (
              <>
                <span className="w-[30px] h-[30px] rounded-full bg-white p-0.5 flex items-center justify-center shrink-0 overflow-hidden">
                  <Image
                    src="/astra-head.png"
                    alt=""
                    width={28}
                    height={28}
                    className="w-full h-full object-contain scale-105"
                  />
                </span>
                <span className="text-[12.5px] font-semibold tracking-tight whitespace-nowrap">
                  {t("agent.ask_placeholder", "Ask Astra")}
                </span>
              </>
            )}
          </button>
        )}
      </div>
    </header>
  );
}
