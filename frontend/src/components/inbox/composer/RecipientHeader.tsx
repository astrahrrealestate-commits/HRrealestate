"use client";

import React from "react";
import { ChevronDown, ChevronUp, Lock, ReplyAll } from "lucide-react";
import { useContactSuggestions } from "@/hooks/useContactSuggestions";
import type { ContactSuggestion } from "@/lib/composeWindows";
import { replySubject } from "@/lib/recipientFields";
import { cn } from "@/lib/utils";
import { AddressChipInput } from "./AddressChipInput";
import type { ComposerController } from "./useComposer";
import type { RecipientsController } from "./useRecipients";

interface RecipientHeaderProps {
  r: RecipientsController;
  channel: string;
  recipientName?: string;
  recipientPhone?: string;
  subject?: string;
  isReply: boolean;
  /** Render To, Cc, and Bcc rows inline at all times (Gmail draft card style). */
  inlineAllFields?: boolean;
  className?: string;
  /** Address-book suggestions while typing an address. */
  suggest?: (query: string, chosen: string[]) => ContactSuggestion[];
}

const linkBtn =
  "px-1.5 py-0.5 rounded text-[11.5px] text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]";

/**
 * Who the reply goes to, at the top of the reply box like Gmail: one summary line that opens into To / Cc / Bcc chip
 * fields and the subject. WhatsApp replies show the recipient only (the thread's own number).
 */
export function RecipientHeader({
  r,
  channel,
  recipientName,
  recipientPhone,
  subject,
  isReply,
  inlineAllFields = false,
  className,
  suggest,
}: RecipientHeaderProps) {
  if (channel !== "gmail") {
    if (!recipientName && !recipientPhone) return null;
    return (
      <div className={cn("flex items-center gap-2 py-1.5 text-[12px] min-w-0", className)}>
        <span className="w-12 shrink-0 text-[11.5px] text-[var(--ink-3)]">To</span>
        <span className="truncate text-[var(--ink)]">
          {recipientName && <span className="font-medium">{recipientName}</span>}
          {recipientPhone && (
            <span className="ml-1.5 font-mono tabular-nums text-[11.5px] text-[var(--ink-3)]">{recipientPhone}</span>
          )}
        </span>
      </div>
    );
  }

  const nameFor = (addr: string) =>
    r.toIsDefault && recipientName && addr === r.prefilledTo && recipientName !== addr ? recipientName : undefined;
  const shownSubject = isReply ? replySubject(subject) : (subject ?? "");

  const replyAllButton =
    r.replyAllCc.length > 0 ? (
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          r.flipReplyAll();
        }}
        aria-pressed={r.replyAllOn}
        title={`${r.replyAllOn ? "Remove" : "Add"} ${r.replyAllCc.join(", ")} ${r.replyAllOn ? "from" : "to"} Cc`}
        className={cn(
          "inline-flex items-center gap-1 h-6 px-2 rounded-full border text-[11px] font-medium shrink-0 cursor-pointer transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]",
          r.replyAllOn
            ? "border-[var(--ink)] bg-[var(--ink)] text-[var(--pane)]"
            : "border-[var(--line)] text-[var(--ink-2)] hover:bg-[var(--selected)]"
        )}
      >
        <ReplyAll className="w-3 h-3" />
        <span>{r.replyAllOn ? "Reply all" : `Reply all (+${r.replyAllCc.length})`}</span>
      </button>
    ) : null;

  if (!inlineAllFields && !r.isExpanded && !r.isForward) {
    const copies = r.cc.length + r.bcc.length;
    return (
      <div className={cn("flex items-center gap-2 min-w-0", className)}>
        <button
          type="button"
          onClick={() => r.setIsExpanded(true)}
          aria-expanded={false}
          aria-label="Edit recipients"
          className="flex-1 min-w-0 flex items-center gap-2 py-1.5 text-left text-[12.5px] rounded cursor-pointer group focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]"
        >
          <span className="w-12 shrink-0 text-[11.5px] text-[var(--ink-3)]">To</span>
          <span className="min-w-0 truncate text-[var(--ink)]">
            {r.to ? (
              <>
                <span className="font-medium">{nameFor(r.to) ?? r.to}</span>
                {nameFor(r.to) && <span className="ml-1 text-[var(--ink-3)]">&lt;{r.to}&gt;</span>}
              </>
            ) : (
              <span className="text-red-600">Add a recipient</span>
            )}
            {r.cc.length > 0 && (
              <span className="ml-2 text-[var(--ink-3)]">
                Cc <span className="text-[var(--ink-2)]">{r.cc[0]}</span>
                {r.cc.length > 1 && <span className="tabular-nums"> +{r.cc.length - 1}</span>}
              </span>
            )}
            {r.bcc.length > 0 && (
              <span className="ml-2 text-[var(--ink-3)] tabular-nums">Bcc {r.bcc.length}</span>
            )}
          </span>
          <ChevronDown
            className="w-3.5 h-3.5 shrink-0 text-[var(--ink-3)] group-hover:text-[var(--ink)]"
            aria-hidden="true"
          />
          {copies === 0 && <span className="sr-only">No Cc or Bcc</span>}
        </button>
        {replyAllButton}
      </div>
    );
  }

  if (inlineAllFields) {
    return (
      <div className={cn("min-w-0 divide-y divide-[var(--line)]/70", className)}>
        <AddressChipInput
          label="To"
          single
          chips={r.to ? [r.to] : []}
          chipLabel={nameFor}
          draft={r.toDraft}
          onDraftChange={r.setToDraft}
          onChange={(chips) => r.setTo(chips[0] ?? "")}
          placeholder={r.isForward ? "Enter recipient email" : "name@example.com"}
          autoFocus={r.isForward && !r.to}
          suggest={suggest}
        />
        <AddressChipInput
          label="Cc"
          chips={r.cc}
          draft={r.drafts.cc}
          onDraftChange={(text) => r.setDraft("cc", text)}
          onChange={(list) => r.setCopies("cc", list)}
          placeholder="Add Cc"
          suggest={suggest}
        />
        <AddressChipInput
          label="Bcc"
          chips={r.bcc}
          draft={r.drafts.bcc}
          onDraftChange={(text) => r.setDraft("bcc", text)}
          onChange={(list) => r.setCopies("bcc", list)}
          placeholder="Add Bcc"
          suggest={suggest}
        />
        {r.isForward && (
          <label className="flex items-center gap-2 py-1.5 min-w-0">
            <span className="w-12 shrink-0 text-[11.5px] text-[var(--ink-3)]">Subject</span>
            <input
              type="text"
              aria-label="Subject"
              value={r.forwardSubjectText}
              maxLength={300}
              onChange={(e) => r.setForwardSubjectText(e.target.value)}
              placeholder="Fwd: Subject"
              className="flex-1 min-w-0 bg-transparent text-[12.5px] font-medium text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none"
            />
          </label>
        )}
        {r.error && (
          <p role="alert" className="py-1.5 text-[11.5px] font-medium text-red-600">
            {r.error}
          </p>
        )}
      </div>
    );
  }

  return (
    <div className={cn("min-w-0 divide-y divide-[var(--line)]/70", className)}>
      <AddressChipInput
        label="To"
        single
        chips={r.to ? [r.to] : []}
        chipLabel={nameFor}
        draft={r.toDraft}
        onDraftChange={r.setToDraft}
        onChange={(chips) => r.setTo(chips[0] ?? "")}
        placeholder="name@example.com"
        suggest={suggest}
        trailing={
          <div className="flex items-center gap-0.5 shrink-0 pt-px">
            {!r.showCc && (
              <button type="button" className={linkBtn} onClick={() => r.setShowCc(true)}>
                Cc
              </button>
            )}
            {!r.showBcc && (
              <button type="button" className={linkBtn} onClick={() => r.setShowBcc(true)}>
                Bcc
              </button>
            )}
            {replyAllButton}
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                r.setIsExpanded(false);
              }}
              aria-expanded={true}
              aria-label="Collapse recipients"
              className={cn(linkBtn, "ml-0.5")}
            >
              <ChevronUp className="w-3.5 h-3.5" />
            </button>
          </div>
        }
      />
      {r.showCc && (
        <AddressChipInput
          label="Cc"
          chips={r.cc}
          draft={r.drafts.cc}
          onDraftChange={(text) => r.setDraft("cc", text)}
          onChange={(list) => r.setCopies("cc", list)}
          placeholder="Add people to copy"
          suggest={suggest}
          autoFocus={r.cc.length === 0}
        />
      )}
      {r.showBcc && (
        <AddressChipInput
          label="Bcc"
          chips={r.bcc}
          draft={r.drafts.bcc}
          onDraftChange={(text) => r.setDraft("bcc", text)}
          onChange={(list) => r.setCopies("bcc", list)}
          placeholder="Hidden copies"
          suggest={suggest}
          autoFocus={r.bcc.length === 0}
        />
      )}
      {shownSubject && (
        <div className="flex items-center gap-2 py-1.5 min-w-0" title={isReply ? "A reply keeps the thread's subject" : undefined}>
          <span className="w-12 shrink-0 text-[11.5px] text-[var(--ink-3)]">Subject</span>
          <span className="flex-1 min-w-0 truncate text-[12.5px] text-[var(--ink-2)]">{shownSubject}</span>
          {isReply && <Lock className="w-3 h-3 shrink-0 text-[var(--ink-3)]" aria-label="Kept from the thread" />}
        </div>
      )}
      {r.error && (
        <p role="alert" className="py-1.5 text-[11.5px] font-medium text-red-600">
          {r.error}
        </p>
      )}
    </div>
  );
}

/** The header wired to the composer's own state, for every layout. */
export function ComposerRecipientHeader({
  c,
  inlineAllFields = false,
  className,
}: {
  c: ComposerController;
  inlineAllFields?: boolean;
  className?: string;
}) {
  const isGmail = c.activeChannel === "gmail";
  const suggest = useContactSuggestions(isGmail && (inlineAllFields || c.recipients.isExpanded || c.recipients.isForward));
  return (
    <RecipientHeader
      r={c.recipients}
      channel={c.activeChannel}
      recipientName={c.recipientName}
      recipientPhone={c.recipientPhone}
      subject={c.subject}
      isReply={c.isReply}
      inlineAllFields={inlineAllFields}
      className={className}
      suggest={isGmail ? suggest : undefined}
    />
  );
}
