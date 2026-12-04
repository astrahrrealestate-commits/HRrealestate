"use client";

import React from "react";
import { Check, Clock, MailOpen, MessageSquareText, Paperclip } from "lucide-react";
import { cn } from "@/lib/utils";
import { Avatar } from "@/components/ui/Avatar";
import { formatListTime } from "@/lib/dateUtils";
import { categoryLabel } from "@/lib/categoryLabels";

export interface ThreadRowItem {
  id: string;
  contactName: string;
  channel?: "whatsapp" | "gmail" | "portal" | "phone" | string;
  unit: string;
  subject: string;
  snippet: string;
  hasDraft?: boolean;
  lastFromUs?: boolean;
  lastAt: Date | string;
  urgent?: boolean;
  urgency?: "emergency" | "high" | "normal" | "low";
  waitingDays?: number;
  overdueDays?: number;
  chaseCount?: number;
  chaseLimit?: number;
  waitStatus?: "waiting" | "chased" | "escalated" | "promise" | string;
  dueAt?: string | null;
  count?: number;
  /** One of the messages carries a file. */
  hasAttachment?: boolean;
  isRead?: boolean;
  roleLabel?: string;
  category?: string;
  status: "needs_you" | "handled" | "waiting" | string;
}

/** Display label of a thread's category: one of the six business areas, or null (spam, old or unknown values). */
export function formatCategoryLabel(category?: string): string | null {
  return categoryLabel(category);
}

export interface ThreadRowProps {
  t: ThreadRowItem;
  selected?: boolean;
  checked?: boolean;
  onToggleCheck?: (e: React.MouseEvent) => void;
  onSelect?: () => void;
  onDone?: (e: React.MouseEvent) => void;
  onSnooze?: (e: React.MouseEvent) => void;
  /** Shown on hover for a read row, like Gmail. */
  onMarkUnread?: (e: React.MouseEvent) => void;
  onAskAstra?: (e: React.MouseEvent) => void;
  onChase?: (e: React.MouseEvent) => void;
  actionLabel?: string;
  className?: string;
}

/**
 * ThreadRow implements Section 6.1 & Section 5.2:
 * - Line 1: contact name (bold if needs_you) + right: time (Section 3.5) or hover quick actions
 * - Line 2: unit and subject
 * - Line 3: snippet in grey with optional "✦ Draft ready ·" (orange) or "You: " prefix
 * - Right under time: "Urgent" or "Xd waiting" in --accent-ink, plus count if > 1
 * - 8px orange dot at row start for unanswered/needs_you
 * - Selected state: a soft blue fill (no edge bar)
 * - Hover (desktop): Done / Snooze / Mark unread take the place of the time, like Gmail
 */
export function ThreadRow({
  t,
  selected = false,
  checked = false,
  onToggleCheck,
  onSelect,
  onDone,
  onSnooze,
  onMarkUnread,
  onAskAstra,
  onChase,
  actionLabel,
  className,
}: ThreadRowProps) {
  const isUnread = t.isRead === false || (t.isRead === undefined && t.status === "needs_you");
  const needsYou = t.status === "needs_you";
  const categoryLabel = formatCategoryLabel(t.category);
  const showCategory = Boolean(categoryLabel && categoryLabel.toLowerCase() !== t.roleLabel?.toLowerCase());
  const dateObj = t.lastAt instanceof Date ? t.lastAt : new Date(t.lastAt);
  const validDate = !isNaN(dateObj.getTime());
  const formattedTime = validDate ? formatListTime(t.lastAt || dateObj) : "";
  const isoTime = validDate ? dateObj.toISOString() : "";
  const overdueDays = t.overdueDays ?? 0;
  const chaseCount = t.chaseCount ?? 0;
  const chaseTag = chaseCount > 0 ? ` · Chase ${chaseCount}/${t.chaseLimit ?? 2}` : "";
  const isEscalated = t.waitStatus === "escalated";
  const canMarkUnread = Boolean(onMarkUnread) && !isUnread;
  const hasHoverActions = Boolean(onDone || onSnooze || canMarkUnread);
  const messageCount = t.count ?? 1;
  const hoverBtn =
    "p-1 rounded text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]";
  const dueShort =
    t.dueAt && !isNaN(new Date(t.dueAt).getTime())
      ? new Date(t.dueAt).toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short" })
      : null;

  const urgencyAndWaitBadges = (
    <>
      {t.urgency === "emergency" ? (
        <span className="font-bold text-[#E14D12] text-[11px] uppercase tracking-wide">
          Emergency
        </span>
      ) : (t.urgent || t.urgency === "high") ? (
        <span className="font-semibold text-[var(--accent-ink)] text-xs">
          Urgent
        </span>
      ) : null}

      {isEscalated ? (
        <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-[#E14D12]/12 text-[#E14D12] text-[11px] font-bold">
          Escalated{overdueDays > 0 ? ` · ${overdueDays}d overdue` : ""}
        </span>
      ) : overdueDays > 0 ? (
        <span className="inline-flex items-center px-1.5 py-0.5 rounded bg-[#E14D12]/10 text-[#E14D12] text-[11px] font-semibold">
          {overdueDays}d overdue{chaseTag}
        </span>
      ) : t.waitStatus === "promise" && dueShort ? (
        <span className="text-[var(--accent-ink)] text-[11.5px] font-medium">
          Promise · {dueShort}
        </span>
      ) : dueShort && t.status === "waiting" ? (
        <span className="text-[var(--ink-2)] text-[11.5px] font-medium">
          Due {dueShort}{chaseTag}
        </span>
      ) : (t.waitingDays ?? 0) >= 1 ? (
        <span className="text-[var(--accent-ink)] text-xs font-medium">
          {t.waitingDays}d waiting
        </span>
      ) : null}

      {onChase && !t.hasDraft && (
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onChase(e);
          }}
          className="inline-flex items-center px-2 py-0.5 rounded-[var(--radius-ctl)] border border-[#E14D12]/35 bg-[#E14D12]/8 hover:bg-[#E14D12]/15 text-[11px] font-semibold text-[#E14D12] transition-colors cursor-pointer"
        >
          Draft chaser
        </button>
      )}
    </>
  );

  const askAstraButton = onAskAstra ? (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        onAskAstra(e);
      }}
      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[var(--radius-ctl)] border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] text-[11px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] transition-colors cursor-pointer"
    >
      <MessageSquareText className="w-3 h-3" />
      <span>Ask Astra</span>
    </button>
  ) : null;

  return (
    <div
      role="button"
      tabIndex={0}
      data-thread-id={t.id}
      data-selected={selected ? "true" : undefined}
      onClick={onSelect}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onSelect?.();
        }
      }}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "group grid w-full items-start gap-2.5 border-b border-[var(--line)]/60 px-3 sm:px-3.5 py-2.5 text-left transition-colors cursor-pointer relative focus:outline-none focus-visible:ring-1 focus-visible:ring-[var(--accent)]",
        onToggleCheck
          ? "grid-cols-[18px_8px_36px_minmax(0,1fr)] sm:grid-cols-[18px_8px_36px_1fr_auto]"
          : "grid-cols-[8px_36px_minmax(0,1fr)] sm:grid-cols-[8px_40px_1fr_auto]",
        // Transparent, understated row styling: calm transparent surface with subtle soft highlight
        !selected && "bg-transparent hover:bg-black/[0.025] dark:hover:bg-white/[0.035]",
        checked && !selected && "bg-[#1a73e8]/[0.035]",
        selected && "bg-[#1a73e8]/[0.07] text-[var(--ink)]",
        className
      )}
    >
      {onToggleCheck && (
        <span
          className="mt-2.5 flex items-center justify-center"
          onClick={(e) => {
            e.stopPropagation();
            onToggleCheck(e);
          }}
        >
          <input
            type="checkbox"
            checked={checked}
            onChange={() => { }}
            aria-label={`Select ${t.contactName}`}
            className="w-3.5 h-3.5 rounded border-[var(--line-2)] text-[var(--accent)] focus:ring-[var(--accent)] cursor-pointer"
          />
        </span>
      )}
      {/* 8px orange dot or unread dot */}
      <span
        className={cn(
          "mt-4 h-2 w-2 rounded-full flex-shrink-0 transition-colors",
          needsYou ? "bg-[var(--accent)]" : isUnread ? "bg-[var(--ink-2)]" : "bg-transparent"
        )}
      />

      {/* Avatar with tiny channel badge */}
      <Avatar name={t.contactName} channel={t.channel} />

      {/* Text column: Sender name, Flat/Address, Subject, Snippet + clean tag line */}
      <div className="min-w-0 overflow-hidden">
        <div className="flex items-center justify-between gap-2 min-w-0">
          <span
            className={cn(
              "truncate text-[14px] leading-snug min-w-0",
              isUnread ? "font-bold text-[var(--ink)]" : "font-normal text-[var(--ink-2)]"
            )}
          >
            {t.contactName}
            {messageCount > 1 && (
              <span className="ml-1.5 text-[11.5px] font-normal text-[var(--ink-3)] tabular-nums">{messageCount}</span>
            )}
          </span>
          {formattedTime ? (
            <time
              suppressHydrationWarning
              className={cn(
                "sm:hidden font-mono text-[11px] shrink-0 whitespace-nowrap",
                isUnread ? "font-bold text-[var(--ink)]" : "font-medium text-[var(--ink-3)]"
              )}
              title={isoTime || formattedTime}
            >
              {formattedTime}
            </time>
          ) : null}
        </div>

        <span className="block truncate text-[13px] leading-normal mt-0.5" title={t.subject || undefined}>
          {t.unit ? (
            <span className={cn("text-[var(--ink)]", isUnread ? "font-bold" : "font-semibold")}>{t.unit}</span>
          ) : null}
          {t.unit && t.subject ? (
            <span className="text-[var(--ink-3)] font-normal"> · </span>
          ) : null}
          <span className={isUnread ? "font-semibold text-[var(--ink)]" : "font-normal text-[var(--ink-2)]"}>
            {t.subject}
          </span>
        </span>

        <span className={cn("block truncate text-[12.5px] leading-normal", isUnread ? "text-[var(--ink-2)] font-medium" : "text-[var(--ink-3)]")}>
          {t.hasDraft && (
            <span className="text-[var(--accent-ink)] font-semibold mr-1">✦ Draft ready ·</span>
          )}
          {t.lastFromUs && "You: "}
          {t.snippet}
        </span>

        {((t.roleLabel && t.roleLabel !== "Contact" && t.roleLabel !== "Tenant") || showCategory) && (
          <div className="mt-1 flex items-center gap-1.5 flex-wrap">
            {t.roleLabel && t.roleLabel !== "Contact" && t.roleLabel !== "Tenant" && (
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-semibold bg-[var(--selected)] text-[var(--ink-2)] leading-tight">
                {t.roleLabel}
              </span>
            )}
            {showCategory && (
              <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-medium bg-[var(--selected)]/80 text-[var(--ink-2)] leading-tight">
                {categoryLabel}
              </span>
            )}
          </div>
        )}

        {/* Mobile meta/action strip so sender, subject, and snippet keep 100% width */}
        <div className="flex sm:hidden flex-wrap items-center gap-1.5 mt-1.5 text-xs">
          {urgencyAndWaitBadges}
          {askAstraButton}
          {t.hasAttachment && (
            <Paperclip className="w-3 h-3 text-[var(--ink-3)] ml-auto" aria-label="Has attachment" />
          )}
        </div>
      </div>

      {/* Desktop right column: Time & urgency / waiting indicator */}
      <span className="hidden sm:flex flex-col items-end gap-1 whitespace-nowrap text-xs flex-shrink-0 pt-0.5">
        {formattedTime ? (
          <time
            suppressHydrationWarning
            className={cn(
              "font-mono text-[12px] inline-flex items-center gap-1",
              hasHoverActions && "group-hover:hidden group-focus-within:hidden",
              isUnread ? "font-bold text-[var(--ink)]" : "font-medium text-[var(--ink-3)]"
            )}
            title={isoTime || formattedTime}
          >
            {t.hasAttachment && <Paperclip className="w-3 h-3 text-[var(--ink-3)]" aria-label="Has attachment" />}
            {formattedTime}
          </time>
        ) : null}

        {/* Quick hover actions (Section 5.2), in place of the time like Gmail */}
        {hasHoverActions && (
          <span className="hidden group-hover:inline-flex group-focus-within:inline-flex items-center gap-0.5 -mr-1 -mt-0.5">
            {onDone && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onDone(e);
                }}
                title="Mark as done (e)"
                aria-label="Mark as done"
                className={hoverBtn}
              >
                <Check className="w-3.5 h-3.5" />
              </button>
            )}
            {onSnooze && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onSnooze(e);
                }}
                title="Snooze"
                aria-label="Snooze"
                className={hoverBtn}
              >
                <Clock className="w-3.5 h-3.5" />
              </button>
            )}
            {canMarkUnread && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onMarkUnread?.(e);
                }}
                title="Mark as unread"
                aria-label="Mark as unread"
                className={hoverBtn}
              >
                <MailOpen className="w-3.5 h-3.5" />
              </button>
            )}
          </span>
        )}

        <div className="flex items-center gap-1.5">
          {urgencyAndWaitBadges}

          {actionLabel && (
            <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-[var(--radius-ctl)] border border-[var(--line)] bg-[var(--bg)] text-[11px] font-semibold text-[var(--ink)]">
              {actionLabel}
            </span>
          )}

          {askAstraButton}

        </div>
      </span>
    </div>
  );
}
