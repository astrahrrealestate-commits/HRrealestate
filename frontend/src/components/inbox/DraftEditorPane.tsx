"use client";

import React, { useState } from "react";
import Link from "next/link";
import {
  ArrowLeft,
  ExternalLink,
  Languages,
  Loader2,
  Mail,
  Save,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { SendConfirmModal } from "@/components/common/SendConfirmModal";
import {
  discardDraft,
  sendDraft,
  translateText,
  updateDraft,
  type DraftItem,
} from "@/lib/api";
import { parseEmailList } from "@/lib/emailRecipients";
import { cn } from "@/lib/utils";

interface DraftEditorPaneProps {
  draft: DraftItem;
  onBack: () => void;
  onUpdated: (item: DraftItem) => void;
  onRemoved: (draftId: string, toastMsg: string) => void;
  onToast: (msg: string) => void;
}

export function DraftEditorPane({
  draft,
  onBack,
  onUpdated,
  onRemoved,
  onToast,
}: DraftEditorPaneProps) {
  const [toInput, setToInput] = useState(draft.to.join(", "));
  const [ccInput, setCcInput] = useState(draft.cc.join(", "));
  const [bccInput, setBccInput] = useState(draft.bcc.join(", "));
  const [showCopies, setShowCopies] = useState(draft.cc.length > 0 || draft.bcc.length > 0);
  const [subject, setSubject] = useState(draft.subject === "(No subject)" ? "" : draft.subject);
  const [activeVariantIdx, setActiveVariantIdx] = useState(0);
  const [body, setBody] = useState(draft.body);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [sending, setSending] = useState(false);
  const [discarding, setDiscarding] = useState(false);
  const [translating, setTranslating] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);

  const isCompose = draft.kind === "compose";

  const parseCopies = (): { to: string; cc: string[]; bcc: string[] } | null => {
    const parsedTo = parseEmailList(toInput);
    const parsedCc = parseEmailList(ccInput);
    const parsedBcc = parseEmailList(bccInput);
    const invalid = [...parsedTo.invalid, ...parsedCc.invalid, ...parsedBcc.invalid];
    if (invalid.length > 0) {
      setErrorMsg(`Invalid email address: ${invalid[0]}`);
      return null;
    }
    if (draft.editable && parsedTo.valid.length !== 1) {
      setErrorMsg("Enter one valid recipient email address.");
      return null;
    }
    setErrorMsg(null);
    return { to: parsedTo.valid[0] ?? "", cc: parsedCc.valid, bcc: parsedBcc.valid };
  };

  const handleSave = async () => {
    if (!draft.editable || saving) return;
    const recipients = parseCopies();
    if (!recipients) return;
    if (!body.trim()) {
      setErrorMsg("Draft body cannot be empty.");
      return;
    }
    setSaving(true);
    try {
      const res = await updateDraft(draft.id, {
        to: recipients.to,
        cc: recipients.cc,
        bcc: recipients.bcc,
        ...(isCompose ? { subject: subject.trim() } : {}),
        body: body.trim(),
      });
      if (!res.ok) {
        setErrorMsg(res.error);
        return;
      }
      onUpdated(res.item);
      onToast("Draft saved.");
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmSend = async () => {
    if (!draft.sendable || sending) return;
    const recipients = parseCopies();
    if (!recipients) {
      setConfirmOpen(false);
      return;
    }
    if (!body.trim()) {
      setErrorMsg("Draft body cannot be empty.");
      setConfirmOpen(false);
      return;
    }
    setSending(true);
    try {
      const choice = activeVariantIdx === 1 ? "d2" : activeVariantIdx === 2 ? "d3" : "d1";
      const res = await sendDraft(draft.id, {
        choice,
        body: body.trim(),
        to: recipients.to,
        cc: recipients.cc,
        bcc: recipients.bcc,
        ...(isCompose && subject.trim() ? { subject: subject.trim() } : {}),
      });
      if (!res.ok) {
        setErrorMsg(res.error || "Could not send draft.");
        setConfirmOpen(false);
        return;
      }
      setConfirmOpen(false);
      onRemoved(
        draft.id,
        res.delivered?.state === "queued" ? "Queued for sending." : "Email sent.",
      );
    } finally {
      setSending(false);
    }
  };

  const handleDiscard = async () => {
    if (!draft.editable || discarding) return;
    setDiscarding(true);
    try {
      const ok = await discardDraft(draft.id);
      if (!ok) {
        setErrorMsg("Could not discard draft.");
        return;
      }
      onRemoved(draft.id, "Draft discarded.");
    } finally {
      setDiscarding(false);
    }
  };

  const handleTranslate = async () => {
    if (!body.trim() || translating) return;
    setTranslating(true);
    try {
      const res = await translateText(body.trim(), "nl");
      if (res?.text) setBody(res.text);
    } finally {
      setTranslating(false);
    }
  };

  return (
    <div className="flex flex-col h-full min-h-0">
      {/* Header bar */}
      <div className="p-4 sm:px-6 border-b border-[var(--line)] bg-[var(--surface)] space-y-2.5 shrink-0">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={onBack}
              className="md:hidden inline-flex items-center gap-1 text-[12px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] cursor-pointer"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              Back
            </button>
            {draft.source === "estateos" ? (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-blue-50 text-blue-700 border border-blue-200">
                <Sparkles className="w-3 h-3" />
                {isCompose ? "EstateOS Compose Draft" : "EstateOS AI Reply Draft"}
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-100 text-slate-700 border border-slate-200">
                <Mail className="w-3 h-3" />
                Gmail Draft
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            {draft.caseId && draft.kind === "reply" && (
              <Link
                href={`/inbox?thread=${encodeURIComponent(draft.caseId)}`}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-[var(--line)] text-[12px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] hover:bg-[var(--surface-2)]"
              >
                Open Thread
              </Link>
            )}
            {draft.source === "gmail" && (
              <a
                href="https://mail.google.com/mail/#drafts"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#0A1B2F] text-white text-[12px] font-medium hover:bg-[#102845]"
              >
                <span>Open in Gmail</span>
                <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </div>
        </div>

        <h2 className="text-[16px] font-semibold text-[var(--ink)] truncate">
          {subject || draft.subject || "(No subject)"}
        </h2>
      </div>

      {/* Body / Editor */}
      <div className="flex-1 overflow-y-auto p-4 sm:p-6 space-y-4">
        {draft.editable ? (
          <div className="max-w-3xl space-y-3.5">
            {draft.variants.length > 1 && (
              <div className="flex items-center gap-1.5 flex-wrap">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mr-1">
                  AI Variants:
                </span>
                {draft.variants.map((variantText, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => {
                      setActiveVariantIdx(idx);
                      setBody(variantText);
                    }}
                    className={cn(
                      "px-2.5 py-1 rounded-full text-[11.5px] font-medium cursor-pointer border transition-colors",
                      activeVariantIdx === idx
                        ? "bg-[#0A1B2F] text-white border-[#0A1B2F] dark:bg-[#1a73e8] dark:border-[#1a73e8]"
                        : "bg-[var(--surface)] text-[var(--ink-2)] border-[var(--line)] hover:bg-[var(--surface-2)]",
                    )}
                  >
                    Draft {idx + 1}
                  </button>
                ))}
              </div>
            )}

            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                  To
                </label>
                <button
                  type="button"
                  onClick={() => setShowCopies((prev) => !prev)}
                  className="text-[11px] font-medium text-[var(--ink-3)] hover:text-[var(--ink)] cursor-pointer"
                >
                  {showCopies ? "Hide Cc / Bcc" : "+ Cc / Bcc"}
                </button>
              </div>
              <input
                type="email"
                value={toInput}
                onChange={(e) => {
                  setToInput(e.target.value);
                  if (errorMsg) setErrorMsg(null);
                }}
                placeholder="recipient@example.com"
                className="w-full h-9 px-3 rounded-lg border border-[var(--line)] bg-[var(--surface)] text-[13px] text-[var(--ink)] focus:outline-none focus:border-[#1a73e8]"
              />
            </div>

            {showCopies && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                    Cc
                  </label>
                  <input
                    type="text"
                    value={ccInput}
                    onChange={(e) => setCcInput(e.target.value)}
                    placeholder="cc@example.com"
                    className="w-full h-9 px-3 rounded-lg border border-[var(--line)] bg-[var(--surface)] text-[13px] text-[var(--ink)] focus:outline-none focus:border-[#1a73e8]"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                    Bcc
                  </label>
                  <input
                    type="text"
                    value={bccInput}
                    onChange={(e) => setBccInput(e.target.value)}
                    placeholder="bcc@example.com"
                    className="w-full h-9 px-3 rounded-lg border border-[var(--line)] bg-[var(--surface)] text-[13px] text-[var(--ink)] focus:outline-none focus:border-[#1a73e8]"
                  />
                </div>
              </div>
            )}

            <div className="space-y-1">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                Subject
              </label>
              <input
                type="text"
                value={subject}
                disabled={!isCompose}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Email subject..."
                className="w-full h-9 px-3 rounded-lg border border-[var(--line)] bg-[var(--surface)] text-[13px] text-[var(--ink)] focus:outline-none focus:border-[#1a73e8] disabled:bg-[var(--surface-2)] disabled:text-[var(--ink-2)]"
              />
              {!isCompose && (
                <p className="text-[11px] text-[var(--ink-3)]">
                  Reply subject stays locked to the thread subject.
                </p>
              )}
            </div>

            <div className="space-y-1">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
                Message
              </label>
              <textarea
                rows={11}
                value={body}
                onChange={(e) => {
                  setBody(e.target.value);
                  if (errorMsg) setErrorMsg(null);
                }}
                placeholder="Write your email..."
                className="w-full p-3 rounded-xl border border-[var(--line)] bg-[var(--surface)] text-[13.5px] leading-relaxed text-[var(--ink)] focus:outline-none focus:border-[#1a73e8] resize-y"
              />
            </div>

            {errorMsg && (
              <div className="px-3 py-2 rounded-lg bg-rose-50 border border-rose-200 text-[12px] text-rose-700 font-medium">
                {errorMsg}
              </div>
            )}

            <div className="pt-2 flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleTranslate()}
                  disabled={!body.trim() || translating}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--surface)] hover:bg-[var(--surface-2)] text-[12px] font-medium text-[var(--ink-2)] cursor-pointer disabled:opacity-50"
                >
                  {translating ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Languages className="w-3.5 h-3.5" />
                  )}
                  <span>Translate to Dutch</span>
                </button>
                <button
                  type="button"
                  onClick={() => void handleDiscard()}
                  disabled={discarding || saving || sending}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-rose-200 bg-rose-50/70 hover:bg-rose-100 text-[12px] font-medium text-rose-700 cursor-pointer disabled:opacity-50"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>{discarding ? "Discarding..." : "Discard"}</span>
                </button>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => void handleSave()}
                  disabled={saving || sending}
                  className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--surface)] hover:bg-[var(--surface-2)] text-[12.5px] font-semibold text-[var(--ink)] cursor-pointer disabled:opacity-50"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>{saving ? "Saving..." : "Save Draft"}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    if (parseCopies() && body.trim()) setConfirmOpen(true);
                    else if (!body.trim()) setErrorMsg("Draft body cannot be empty.");
                  }}
                  disabled={sending || saving}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-[#0A1B2F] hover:bg-[#102845] text-white text-[12.5px] font-semibold cursor-pointer disabled:opacity-50"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>{sending ? "Sending..." : "Send"}</span>
                </button>
              </div>
            </div>
          </div>
        ) : (
          <div className="max-w-3xl space-y-4">
            <div className="rounded-xl border border-[var(--line)] bg-[var(--surface-2)] p-3.5 text-[12px] text-[var(--ink-2)] space-y-1">
              <div>
                <span className="font-semibold text-[var(--ink)]">To:</span>{" "}
                {draft.to.length > 0 ? draft.to.join(", ") : "(No recipient)"}
              </div>
              {draft.cc.length > 0 && (
                <div>
                  <span className="font-semibold text-[var(--ink)]">Cc:</span> {draft.cc.join(", ")}
                </div>
              )}
              {draft.mailbox && (
                <div>
                  <span className="font-semibold text-[var(--ink)]">Mailbox:</span> {draft.mailbox}
                </div>
              )}
            </div>

            <div className="rounded-xl border border-[var(--line)] bg-[var(--surface)] p-5">
              {draft.bodyHtml ? (
                <div
                  className="prose prose-sm max-w-none text-[var(--ink)]"
                  dangerouslySetInnerHTML={{ __html: draft.bodyHtml }}
                />
              ) : (
                <pre className="whitespace-pre-wrap font-sans text-[13.5px] leading-relaxed text-[var(--ink)]">
                  {draft.body || "(Empty draft)"}
                </pre>
              )}
            </div>
          </div>
        )}
      </div>

      <SendConfirmModal
        isOpen={confirmOpen}
        channel="gmail"
        lockedRecipients={{
          to: parseEmailList(toInput).valid[0] || "",
          cc: parseEmailList(ccInput).valid,
          bcc: parseEmailList(bccInput).valid,
        }}
        subject={subject || draft.subject}
        body={body}
        isSending={sending}
        onConfirm={() => void handleConfirmSend()}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
