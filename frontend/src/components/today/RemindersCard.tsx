"use client";

import React, { useState } from "react";
import { Bell, Check, Clock, Plus, Repeat, Trash2, X } from "lucide-react";
import type {
  CreateReminderPayload,
  DashboardReminder,
  ReminderCategory,
  ReminderRecurrence,
} from "@/lib/api";
import { formatReminderDueLabel } from "@/lib/dashboardFormat";
import { useLanguage } from "@/context/LanguageContext";
import { cn, formatCurrency } from "@/lib/utils";

interface RemindersCardProps {
  items: DashboardReminder[];
  known: boolean;
  onAdd: (payload: CreateReminderPayload) => Promise<DashboardReminder | null>;
  onComplete: (id: string) => Promise<{ nextReminder: DashboardReminder | null } | null>;
  onSnooze: (id: string, days?: number) => Promise<boolean>;
  onDelete: (id: string) => Promise<boolean>;
  onFeedback?: (msg: string) => void;
}

export function RemindersCard({
  items,
  known,
  onAdd,
  onComplete,
  onSnooze,
  onDelete,
  onFeedback,
}: RemindersCardProps) {
  const { t } = useLanguage();
  const [isFormOpen, setIsFormOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [amountStr, setAmountStr] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [recurrence, setRecurrence] = useState<ReminderRecurrence>("monthly");
  const [category, setCategory] = useState<ReminderCategory>("bill");
  const [submitting, setSubmitting] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) {
      setFormError("Enter a reminder title (e.g. Pay AWS bill).");
      return;
    }
    const parsedAmount = amountStr.trim() ? Number(amountStr) : undefined;
    if (parsedAmount !== undefined && (Number.isNaN(parsedAmount) || parsedAmount < 0)) {
      setFormError("Amount must be a positive number.");
      return;
    }

    setSubmitting(true);
    setFormError(null);
    const created = await onAdd({
      title: trimmed,
      due_date: dueDate || null,
      amount_eur: parsedAmount ?? null,
      recurrence,
      category,
    });
    setSubmitting(false);

    if (!created) {
      setFormError("Could not save reminder. Try again.");
      return;
    }

    setTitle("");
    setAmountStr("");
    setDueDate("");
    setRecurrence("monthly");
    setCategory("bill");
    setIsFormOpen(false);
    onFeedback?.(
      created.recurrence === "monthly"
        ? `Added monthly reminder: ${created.title}`
        : `Added reminder: ${created.title}`
    );
  };

  const handleComplete = async (item: DashboardReminder) => {
    setBusyId(item.id);
    const res = await onComplete(item.id);
    setBusyId(null);
    if (!res) {
      onFeedback?.("Could not mark reminder done.");
      return;
    }
    if (res.nextReminder?.due_date) {
      onFeedback?.(`Marked done · next scheduled for ${res.nextReminder.due_date}`);
    } else {
      onFeedback?.(`Marked done: ${item.title}`);
    }
  };

  const handleSnooze = async (item: DashboardReminder) => {
    setBusyId(item.id);
    const ok = await onSnooze(item.id, 1);
    setBusyId(null);
    if (ok) onFeedback?.(`Snoozed 1 day: ${item.title}`);
  };

  const handleDelete = async (item: DashboardReminder) => {
    setBusyId(item.id);
    const ok = await onDelete(item.id);
    setBusyId(null);
    if (ok) onFeedback?.(`Removed reminder: ${item.title}`);
  };

  const dueCount = items.filter((r) => r.overdue || r.due_today).length;

  return (
    <section
      data-testid="reminders-card"
      className="bg-white border border-[var(--line)] rounded-xl overflow-hidden"
    >
      <div className="px-4 py-3 border-b border-[var(--line)]/70 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Bell className="w-4 h-4 text-[var(--ink-3)] shrink-0 stroke-[1.5]" />
          <h2 className="text-[14px] font-semibold text-[var(--ink)] truncate">
            {t("today.reminders_title")}
          </h2>
          {dueCount > 0 && (
            <span className="px-1.5 py-0.5 rounded bg-[var(--accent)]/10 text-[var(--accent-ink)] text-[11px] font-mono font-semibold tabular-nums shrink-0">
              {dueCount} due
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={() => {
            setIsFormOpen((prev) => !prev);
            setFormError(null);
          }}
          className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md border border-[var(--line)] bg-white hover:bg-[var(--selected)] text-xs font-medium text-[var(--ink)] cursor-pointer transition-colors shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--ink)]"
        >
          {isFormOpen ? (
            <>
              <X className="w-3.5 h-3.5 stroke-[1.5]" />
              <span>{t("Cancel")}</span>
            </>
          ) : (
            <>
              <Plus className="w-3.5 h-3.5 stroke-[1.5]" />
              <span>{t("today.reminders_add")}</span>
            </>
          )}
        </button>
      </div>

      {isFormOpen && (
        <form
          onSubmit={handleSubmit}
          className="px-4 py-3 bg-[var(--bg)]/50 border-b border-[var(--line)]/70 space-y-2.5"
        >
          <div>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Pay AWS bill, Gemini API, VvE fee…"
              maxLength={200}
              aria-label="Reminder title"
              className="w-full px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-white text-[13px] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:ring-2 focus:ring-[var(--ink)]"
            />
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            <input
              type="number"
              step="0.01"
              min="0"
              value={amountStr}
              onChange={(e) => setAmountStr(e.target.value)}
              placeholder="€ Amount"
              aria-label="Amount in EUR"
              className="px-2.5 py-1.5 rounded-lg border border-[var(--line)] bg-white text-xs font-mono tabular-nums text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none focus:ring-2 focus:ring-[var(--ink)]"
            />
            <input
              type="date"
              value={dueDate}
              onChange={(e) => setDueDate(e.target.value)}
              aria-label="Due date"
              className="px-2 py-1.5 rounded-lg border border-[var(--line)] bg-white text-xs font-mono text-[var(--ink)] focus:outline-none focus:ring-2 focus:ring-[var(--ink)]"
            />
            <select
              value={recurrence}
              onChange={(e) => setRecurrence(e.target.value as ReminderRecurrence)}
              aria-label="Recurrence"
              className="px-2 py-1.5 rounded-lg border border-[var(--line)] bg-white text-xs text-[var(--ink)] focus:outline-none focus:ring-2 focus:ring-[var(--ink)]"
            >
              <option value="monthly">{t("today.reminders_monthly")}</option>
              <option value="weekly">{t("today.reminders_weekly")}</option>
              <option value="none">{t("today.reminders_once")}</option>
            </select>
            <select
              value={category}
              onChange={(e) => setCategory(e.target.value as ReminderCategory)}
              aria-label="Reminder category"
              className="px-2 py-1.5 rounded-lg border border-[var(--line)] bg-white text-xs text-[var(--ink)] focus:outline-none focus:ring-2 focus:ring-[var(--ink)]"
            >
              <option value="bill">Bill</option>
              <option value="ops">Ops</option>
              <option value="follow_up">Follow-up</option>
            </select>
          </div>

          {formError && (
            <p role="alert" className="text-xs text-[#E14D12]">
              {formError}
            </p>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitting}
              className="px-3 py-1.5 rounded-lg bg-[var(--ink)] hover:bg-[var(--ink)]/90 text-white text-xs font-semibold cursor-pointer disabled:opacity-50"
            >
              {submitting ? "Saving…" : t("Save")}
            </button>
          </div>
        </form>
      )}

      {!known && items.length === 0 ? (
        <div className="p-4 space-y-2 animate-pulse" aria-busy="true">
          <div className="h-10 rounded-lg bg-[var(--selected)]" />
          <div className="h-10 rounded-lg bg-[var(--selected)]" />
        </div>
      ) : items.length === 0 ? (
        <div className="px-4 py-4 text-[12.5px] text-[var(--ink-3)]">{t("today.reminders_empty")}</div>
      ) : (
        <ul className="divide-y divide-[var(--line)]/50">
          {items.map((item) => {
            const busy = busyId === item.id;
            const dueLabel = formatReminderDueLabel(item);
            return (
              <li
                key={item.id}
                className="px-4 py-2.5 flex items-center justify-between gap-3 hover:bg-[var(--bg)]/50 transition-colors"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5 min-w-0">
                    <span className="text-[13px] font-medium text-[var(--ink)] truncate">
                      {item.title}
                    </span>
                    {item.recurrence !== "none" && (
                      <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-[var(--selected)] text-[10px] font-mono text-[var(--ink-2)] shrink-0">
                        <Repeat className="w-2.5 h-2.5 stroke-[1.5]" />
                        {item.recurrence === "monthly" ? "Monthly" : "Weekly"}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11.5px] mt-0.5">
                    <span
                      className={cn(
                        "font-mono tabular-nums",
                        item.overdue
                          ? "text-[#E14D12] font-semibold"
                          : item.due_today
                            ? "text-[var(--accent-ink)] font-semibold"
                            : "text-[var(--ink-3)]"
                      )}
                    >
                      {dueLabel}
                    </span>
                    {item.amount_eur !== null && (
                      <>
                        <span className="text-[var(--line-2)]">·</span>
                        <span className="font-mono font-semibold tabular-nums text-[var(--ink-2)]">
                          {formatCurrency(item.amount_eur)}
                        </span>
                      </>
                    )}
                  </div>
                </div>

                <div className="shrink-0 flex items-center gap-1">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleComplete(item)}
                    title={t("today.reminders_mark_done")}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-[var(--line)] bg-white hover:bg-[var(--selected)] text-[11px] font-semibold text-[var(--ink)] cursor-pointer disabled:opacity-50"
                  >
                    <Check className="w-3 h-3 stroke-[2]" />
                    <span>{t("today.reminders_mark_done")}</span>
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleSnooze(item)}
                    title={t("today.reminders_snooze")}
                    aria-label={`Snooze ${item.title}`}
                    className="p-1.5 rounded-md text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer disabled:opacity-50"
                  >
                    <Clock className="w-3.5 h-3.5 stroke-[1.5]" />
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => handleDelete(item)}
                    title={t("Delete")}
                    aria-label={`Delete ${item.title}`}
                    className="p-1.5 rounded-md text-[var(--ink-3)] hover:text-[#E14D12] hover:bg-[var(--selected)] cursor-pointer disabled:opacity-50"
                  >
                    <Trash2 className="w-3.5 h-3.5 stroke-[1.5]" />
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
