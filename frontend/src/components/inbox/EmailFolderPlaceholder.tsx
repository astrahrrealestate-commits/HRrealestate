"use client";

import React from "react";
import Link from "next/link";
import { ArrowRight, FileEdit, Inbox, Send, ShieldAlert } from "lucide-react";
import { WorkspaceShell } from "@/components/layout/WorkspaceShell";
import { useLanguage } from "@/context/LanguageContext";

export type EmailPlaceholderKind = "drafts" | "spam";

const PLACEHOLDER_META: Record<
  EmailPlaceholderKind,
  {
    pageTitleKey: string;
    pageTitleFallback: string;
    titleKey: string;
    titleFallback: string;
    descKey: string;
    descFallback: string;
    icon: React.ElementType;
    accentClass: string;
  }
> = {
  drafts: {
    pageTitleKey: "nav.drafts",
    pageTitleFallback: "Drafts",
    titleKey: "nav.drafts_placeholder_title",
    titleFallback: "Drafts folder is coming soon",
    descKey: "nav.drafts_placeholder_desc",
    descFallback:
      "Saved email drafts and work-in-progress replies will appear here so you can review, edit, or send them anytime.",
    icon: FileEdit,
    accentClass: "bg-blue-50 text-blue-600 border-blue-100",
  },
  spam: {
    pageTitleKey: "nav.spam",
    pageTitleFallback: "Spam",
    titleKey: "nav.spam_placeholder_title",
    titleFallback: "Spam folder is coming soon",
    descKey: "nav.spam_placeholder_desc",
    descFallback:
      "Filtered junk messages and quarantined emails will appear here for review or permanent cleanup.",
    icon: ShieldAlert,
    accentClass: "bg-amber-50 text-amber-600 border-amber-100",
  },
};

/** Consistent placeholder view for Email sub-folders that are not yet backed by an API feed. */
export function EmailFolderPlaceholder({ kind }: { kind: EmailPlaceholderKind }) {
  const { t } = useLanguage();
  const meta = PLACEHOLDER_META[kind];
  const Icon = meta.icon;

  return (
    <WorkspaceShell pageTitle={t(meta.pageTitleKey, meta.pageTitleFallback)} hideSearch>
      <div className="flex-1 flex items-center justify-center p-6 sm:p-10 bg-[var(--bg)]/40 pb-24 md:pb-10">
        <div className="max-w-md w-full rounded-[var(--radius-pane)] border border-[var(--line)] bg-[var(--pane)] p-8 text-center shadow-xs space-y-5">
          <div
            className={`w-12 h-12 rounded-2xl border mx-auto flex items-center justify-center ${meta.accentClass}`}
          >
            <Icon className="w-6 h-6" strokeWidth={1.75} />
          </div>

          <div className="space-y-2">
            <h1 className="font-heading text-lg font-bold text-[var(--ink)]">
              {t(meta.titleKey, meta.titleFallback)}
            </h1>
            <p className="text-[13.5px] text-[var(--ink-2)] leading-relaxed">
              {t(meta.descKey, meta.descFallback)}
            </p>
          </div>

          <div className="pt-2 flex flex-wrap items-center justify-center gap-2.5">
            <Link
              href="/inbox"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-[var(--radius-ctl)] bg-[#0A1B2F] text-white text-xs font-semibold hover:bg-[#102845] transition-colors"
            >
              <Inbox className="w-3.5 h-3.5" />
              <span>{t("nav.go_to_inbox", "Go to Inbox")}</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </Link>
            <Link
              href="/sent"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-[var(--radius-ctl)] border border-[var(--line)] bg-[var(--pane)] text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--selected)] text-xs font-semibold transition-colors"
            >
              <Send className="w-3.5 h-3.5" />
              <span>{t("nav.go_to_sent", "View Sent Emails")}</span>
            </Link>
          </div>
        </div>
      </div>
    </WorkspaceShell>
  );
}
