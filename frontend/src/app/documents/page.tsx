"use client";

import React, { Suspense } from "react";
import { TopCommandBar } from "@/components/layout/TopCommandBar";
import { MobileTabBar } from "@/components/layout/MobileTabBar";
import { AstraDockSlot } from "@/components/assistant/AstraDockSlot";
import { useSuperAgent } from "@/context/SuperAgentContext";
import { DocumentLibrarySection } from "@/components/knowledge/DocumentLibrarySection";
import { Loader2 } from "lucide-react";

export default function DocumentsPage() {
  const superAgent = useSuperAgent();

  return (
    <div className="h-dvh w-full bg-[#0A1B2F] flex flex-col font-sans text-[var(--ink)] overflow-hidden">
      <TopCommandBar pageTitle="Documents" hideSearch onAskAgent={superAgent.toggleOpen} />
      <div className="flex-1 flex flex-row overflow-hidden min-h-0 w-full relative">
        <main className="flex-1 m-0 md:mr-[10px] md:mb-[10px] bg-[var(--pane)] md:rounded-[14px] md:border md:border-[#162B45] overflow-y-auto overflow-x-hidden p-4 sm:p-6 lg:p-8 space-y-6 pb-24 md:pb-8">
          <div className="max-w-5xl mx-auto">
            <Suspense
              fallback={
                <div className="flex items-center justify-center py-12 text-xs text-[var(--ink-3)]">
                  <Loader2 className="w-4 h-4 animate-spin mr-2" />
                  Loading documents…
                </div>
              }
            >
              <DocumentLibrarySection />
            </Suspense>
          </div>
        </main>
        <AstraDockSlot currentPageName="Documents" />
      </div>
      <MobileTabBar />
    </div>
  );
}
