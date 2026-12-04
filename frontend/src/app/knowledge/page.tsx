"use client";

import React, { Suspense } from "react";
import { Loader2, BookOpen } from "lucide-react";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { KnowledgeBasePanel } from "@/components/settings/KnowledgeBasePanel";

export default function KnowledgePage() {
  return (
    <Suspense
      fallback={
        <div className="flex h-dvh items-center justify-center bg-[var(--bg)] text-xs text-[var(--ink-3)]">
          <Loader2 className="w-5 h-5 animate-spin mr-2 text-[var(--accent)]" />
          Loading Knowledge Base…
        </div>
      }
    >
      <WorkspaceShell
        pageTitle="Knowledge Base"
        agentPageName="Knowledge Base"
        hideSearch
        cardClassName="bg-[var(--bg)]"
      >
        <main className="flex-1 overflow-y-auto overflow-x-hidden p-4 sm:p-6 lg:p-8 pb-24 md:pb-8">
          <div className="max-w-4xl mx-auto space-y-6">
            <div className="pb-4 border-b border-[var(--line)]">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-[var(--pane)] border border-[var(--line)] flex items-center justify-center text-[var(--accent)] shadow-2xs">
                  <BookOpen className="w-4 h-4" />
                </div>
                <h1 className="text-xl sm:text-2xl font-heading font-bold text-[var(--ink)] tracking-tight">
                  Knowledge Base
                </h1>
              </div>
              <p className="text-xs sm:text-[13px] text-[var(--ink-2)] mt-1.5">
                Writing persona, tone guidelines, and uploaded property documents.
              </p>
            </div>
            <KnowledgeBasePanel />
          </div>
        </main>
      </WorkspaceShell>
    </Suspense>
  );
}
