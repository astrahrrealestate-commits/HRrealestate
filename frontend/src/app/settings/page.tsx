"use client";

import React, { useState, useMemo, Suspense, useEffect } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { TopCommandBar } from "@/components/layout/TopCommandBar";
import { MobileTabBar } from "@/components/layout/MobileTabBar";
import {
  ChevronRight,
  ArrowLeft,
  ShieldCheck,
  UserRound,
  BookOpen,
  Plug,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { SETTING_GROUPS } from "@/data/settingsMockData";
import { AskEstateOSPanel } from "@/components/assistant/AskEstateOSPanel";
import { ResizeHandle, usePersistedPaneSize } from "@/components/ui/ResizableSplit";
import { MemoryRulesManager } from "@/components/settings/MemoryRulesManager";
import { PauseSendingCard } from "@/components/settings/PauseSendingCard";
import { ProfileSettingsPanel } from "@/components/settings/ProfileSettingsPanel";
import { KnowledgeBasePanel } from "@/components/settings/KnowledgeBasePanel";
import { ConnectionsPanel } from "@/components/settings/ConnectionsPanel";

function SettingsContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const {
    size: listWidth,
    applyDelta: applyListDelta,
    commitSize: commitListWidth,
    resetSize: resetListWidth,
  } = usePersistedPaneSize("estateos_settings_list_w", 264, 210, 380);

  const groupParam = searchParams.get("group");

  const [selectedGroupId, setSelectedGroupId] = useState<string>(
    groupParam && SETTING_GROUPS.some((g) => g.id === groupParam)
      ? groupParam
      : SETTING_GROUPS[0].id
  );

  useEffect(() => {
    if (groupParam && SETTING_GROUPS.some((g) => g.id === groupParam)) {
      setSelectedGroupId(groupParam);
    }
  }, [groupParam]);

  const activeGroup = useMemo(() => {
    return (
      SETTING_GROUPS.find((g) => g.id === selectedGroupId) ||
      SETTING_GROUPS[0]
    );
  }, [selectedGroupId]);

  const handleSelectGroup = (groupId: string) => {
    setSelectedGroupId(groupId);
    if (window.innerWidth < 768) {
      router.push(`/settings?group=${groupId}`);
    }
  };

  const handleMobileBack = () => {
    router.push("/settings");
  };

  const isMobile = typeof window !== "undefined" && window.innerWidth < 768;
  const isMobileGroupScreen = Boolean(groupParam && isMobile);

  const getGroupIcon = (id: string) => {
    switch (id) {
      case "profile":
        return UserRound;
      case "governance":
        return ShieldCheck;
      case "knowledge":
        return BookOpen;
      case "connections":
        return Plug;
      default:
        return UserRound;
    }
  };

  const getGroupHint = (id: string) => {
    switch (id) {
      case "profile":
        return "Name, photo, language & theme";
      case "governance":
        return "Sending controls & AI instructions";
      case "knowledge":
        return "Persona & uploaded documents";
      case "connections":
        return "Google, WhatsApp & BRIXX sync";
      default:
        return "";
    }
  };

  const renderGroupContent = (groupId: string) => {
    switch (groupId) {
      case "profile":
        return <ProfileSettingsPanel />;
      case "governance":
        return (
          <div className="space-y-5">
            <PauseSendingCard />
            <MemoryRulesManager />
          </div>
        );
      case "knowledge":
        return <KnowledgeBasePanel />;
      case "connections":
        return <ConnectionsPanel />;
      default:
        return <ProfileSettingsPanel />;
    }
  };

  return (
    <div className="h-dvh bg-[#0A1B2F] flex font-sans antialiased text-[var(--ink)] overflow-hidden">
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden bg-[#0A1B2F]">
        <TopCommandBar pageTitle="Settings" hideSearch={true} />

        <div className="flex-1 flex flex-row overflow-hidden min-h-0 w-full relative">
          <div className="flex-1 m-0 md:mr-[10px] md:mb-[10px] bg-[var(--pane)] md:rounded-[14px] border border-[#162B45] shadow-[0_2px_8px_rgba(0,0,0,0.2)] flex flex-col overflow-hidden relative transition-colors">
            {/* DESKTOP LAYOUT */}
            <div className="hidden md:flex flex-1 overflow-hidden">
              {/* Left Category Column */}
              <div
                style={{ width: listWidth }}
                className="shrink-0 border-r border-[var(--line)] bg-[var(--pane)] flex flex-col transition-colors"
              >
                <div className="px-5 py-5 border-b border-[var(--line)]">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">
                    Workspace
                  </span>
                  <h2 className="text-[18px] font-heading font-semibold text-[var(--ink)] tracking-tight">
                    Settings
                  </h2>
                </div>

                <div className="flex-1 overflow-y-auto p-2.5 space-y-1">
                  {SETTING_GROUPS.map((group) => {
                    const isSelected = group.id === activeGroup.id;
                    const Icon = getGroupIcon(group.id);

                    return (
                      <button
                        key={group.id}
                        type="button"
                        onClick={() => handleSelectGroup(group.id)}
                        className={cn(
                          "w-full text-left px-3.5 py-3 rounded-xl transition-colors flex items-center justify-between gap-2 cursor-pointer",
                          isSelected
                            ? "bg-[var(--selected)] text-[var(--ink)]"
                            : "hover:bg-[var(--selected)]/50 text-[var(--ink-2)]"
                        )}
                      >
                        <div className="flex items-center gap-3 min-w-0">
                          <Icon
                            className={cn(
                              "w-4 h-4 shrink-0",
                              isSelected ? "text-[var(--ink)]" : "text-[var(--ink-3)]"
                            )}
                          />
                          <div className="min-w-0">
                            <span className="text-[13.5px] font-semibold block truncate">
                              {group.title}
                            </span>
                            <span className="text-[11.5px] text-[var(--ink-3)] block truncate mt-0.5">
                              {getGroupHint(group.id)}
                            </span>
                          </div>
                        </div>
                        <ChevronRight className="w-4 h-4 text-[var(--ink-3)] shrink-0" />
                      </button>
                    );
                  })}
                </div>
              </div>

              <ResizeHandle
                orientation="horizontal"
                onDragDelta={applyListDelta}
                onDragEnd={commitListWidth}
                onDoubleClick={resetListWidth}
                ariaLabel="Resize settings categories"
              />

              {/* Right Content Column */}
              <div className="flex-1 bg-[var(--pane)] overflow-y-auto px-8 py-7 transition-colors">
                <div className="max-w-3xl space-y-6">
                  <div className="border-b border-[var(--line)] pb-4">
                    <h2 className="text-[22px] font-heading font-bold text-[var(--ink)] tracking-tight">
                      {activeGroup.title}
                    </h2>
                    <p className="text-[13px] text-[var(--ink-3)] mt-1">
                      {activeGroup.description}
                    </p>
                  </div>

                  {renderGroupContent(activeGroup.id)}

                  <div className="text-xs text-[var(--ink-3)] flex items-center gap-1.5 pt-1">
                    <ShieldCheck className="w-4 h-4 text-emerald-500 shrink-0" />
                    <span>EstateOS policies comply with Dutch Tenancy Law (Burgerlijk Wetboek Boek 7).</span>
                  </div>
                </div>
              </div>
            </div>

            {/* MOBILE LAYOUT */}
            <div className="md:hidden flex-1 flex flex-col min-w-0 overflow-y-auto">
              {!isMobileGroupScreen ? (
                <div className="flex-1 flex flex-col bg-[var(--bg)] pb-[calc(4.5rem+env(safe-area-inset-bottom))]">
                  <div className="p-4 border-b border-[var(--line)] bg-[var(--pane)]">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] block mb-1">
                      Workspace
                    </span>
                    <div className="text-[16px] font-semibold text-[var(--ink)]">
                      Settings
                    </div>
                  </div>

                  <div className="divide-y divide-[var(--line)] bg-[var(--pane)]">
                    {SETTING_GROUPS.map((group) => {
                      const Icon = getGroupIcon(group.id);
                      return (
                        <button
                          key={group.id}
                          type="button"
                          onClick={() => handleSelectGroup(group.id)}
                          className="w-full text-left p-4 flex items-center justify-between hover:bg-[var(--selected)]/40 transition-colors cursor-pointer min-h-[64px]"
                        >
                          <div className="flex items-center gap-3.5 min-w-0 pr-2">
                            <Icon className="w-5 h-5 text-[var(--ink-2)] shrink-0" />
                            <div className="min-w-0">
                              <span className="font-semibold text-[15px] text-[var(--ink)] block truncate">
                                {group.title}
                              </span>
                              <span className="text-xs text-[var(--ink-3)] block truncate mt-0.5">
                                {group.description}
                              </span>
                            </div>
                          </div>
                          <ChevronRight className="w-4 h-4 text-[var(--ink-3)] shrink-0 ml-1" />
                        </button>
                      );
                    })}
                  </div>
                </div>
              ) : (
                <div className="flex-1 flex flex-col bg-[var(--bg)] h-full pb-[calc(4.5rem+env(safe-area-inset-bottom))]">
                  <div className="h-14 px-4 border-b border-[var(--line)] flex items-center gap-2 shrink-0 bg-[var(--pane)]">
                    <button
                      type="button"
                      onClick={handleMobileBack}
                      className="p-1 -ml-1 text-[var(--ink-2)] hover:text-[var(--ink)] cursor-pointer"
                      aria-label="Back to settings"
                    >
                      <ArrowLeft className="w-5 h-5" />
                    </button>
                    <h2 className="text-[15px] font-bold text-[var(--ink)] truncate">
                      {activeGroup.title}
                    </h2>
                  </div>

                  <div className="flex-1 overflow-y-auto p-4">
                    {renderGroupContent(activeGroup.id)}
                  </div>
                </div>
              )}
            </div>
          </div>

          <AskEstateOSPanel currentPageName="Settings" />
        </div>
      </div>

      <MobileTabBar />
    </div>
  );
}

export default function SettingsPage() {
  return (
    <Suspense fallback={<div className="h-dvh bg-[#0A1B2F] flex items-center justify-center text-white text-sm">Loading Settings...</div>}>
      <SettingsContent />
    </Suspense>
  );
}
