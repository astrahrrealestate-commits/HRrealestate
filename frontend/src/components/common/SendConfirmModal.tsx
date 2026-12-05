"use client";

import React, { useCallback, useEffect, useState } from "react";
import { getInboxSignature } from "@/lib/api";
import { addressIn, dialogRecipients, parseEmailList, type SendRecipients } from "@/lib/emailRecipients";
import { SignatureControl } from "@/components/inbox/composer/SignatureControl";
import { FileText, Mail, MessageSquare, Paperclip, ReplyAll, SendHorizontal, X } from "lucide-react";

export type { SendRecipients };

export interface SendConfirmModalProps {
  /** The address itself, when `recipient` is a label with a name in it. */
  toAddress?: string;
  editableRecipient?: boolean;
  editableSubject?: boolean;
  initialCc?: string[];
  initialBcc?: string[];
  replyAllCc?: string[];
  /**
   * Recipients already chosen and checked elsewhere (the inbox reply box). The dialog then shows them read-only and
   * sends exactly these, so what he confirms is what he saw.
   */
  lockedRecipients?: SendRecipients;
  isOpen: boolean;
  channel: string;
  recipient?: string;
  subject?: string;
  body: string;
  attachmentCount?: number;
  isSending?: boolean;
  onConfirm: (recipients?: SendRecipients) => void;
  onSaveDraft?: (recipients?: SendRecipients) => void;
  onCancel: () => void;
}

/** Confirmation dialog shown before dispatching an email or WhatsApp message. */
export function SendConfirmModal({
  isOpen,
  channel,
  recipient,
  toAddress,
  editableRecipient = true,
  editableSubject = false,
  initialCc,
  initialBcc,
  replyAllCc,
  lockedRecipients,
  subject,
  body,
  attachmentCount = 0,
  isSending = false,
  onConfirm,
  onSaveDraft,
  onCancel,
}: SendConfirmModalProps) {
  const isGmail = channel.toLowerCase() === "gmail" || channel.toLowerCase() === "email";
  const isForward = Boolean(lockedRecipients?.forward);
  const channelLabel = isForward ? "Forward (Gmail)" : isGmail ? "Email (Gmail)" : "WhatsApp";
  const prefilledTo = addressIn(toAddress ?? recipient);
  const [toInput, setToInput] = useState<string | null>(null); // null = untouched, show the prefilled address
  const [ccInput, setCcInput] = useState("");
  const [bccInput, setBccInput] = useState("");
  const [subjectInput, setSubjectInput] = useState<string | null>(null);
  const [recipientError, setRecipientError] = useState<string | null>(null);
  const [defaultSig, setDefaultSig] = useState<{ text: string; enabled: boolean; suggested: string | null }>({
    text: "",
    enabled: false,
    suggested: null,
  });
  const [sigOverride, setSigOverride] = useState<{ enabled?: boolean; text?: string } | null>(null);

  const handleCloseModal = useCallback(() => {
    setSigOverride(null);
    onCancel();
  }, [onCancel]);

  useEffect(() => {
    if (!isOpen) {
      setToInput(null);
      setCcInput("");
      setBccInput("");
      setSubjectInput(null);
      setRecipientError(null);
      return;
    }
    if (initialCc && initialCc.length > 0) {
      setCcInput(initialCc.join(", "));
    }
    if (initialBcc && initialBcc.length > 0) {
      setBccInput(initialBcc.join(", "));
    }
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !isSending) handleCloseModal();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isSending, handleCloseModal, initialCc, initialBcc]);

  useEffect(() => {
    if (!isOpen || !isGmail || lockedRecipients) return;
    let active = true;
    void getInboxSignature().then((sig) => {
      if (!active || !sig) return;
      setDefaultSig({
        text: sig.emailSignature ?? "",
        enabled: sig.signatureEnabled && Boolean(sig.emailSignature?.trim()),
        suggested: sig.suggestedSignature ?? null,
      });
    });
    return () => {
      active = false;
    };
  }, [isOpen, isGmail, lockedRecipients]);

  if (!isOpen) return null;

  const sigEnabled = sigOverride?.enabled ?? defaultSig.enabled;
  const sigText = sigOverride?.text ?? defaultSig.text;
  const modalSig = isGmail && !lockedRecipients && sigEnabled ? sigText.trim() : "";
  const previewSignature = lockedRecipients?.signature ?? (modalSig || undefined);

  const showFields = isGmail && editableRecipient && !lockedRecipients;

  const handleDispatch = (cb?: (recipients?: SendRecipients) => void) => {
    if (!cb) return;
    if (lockedRecipients) {
      cb(lockedRecipients);
      return;
    }
    if (!showFields) {
      setSigOverride(null);
      cb(modalSig ? { cc: [], bcc: [], signature: modalSig } : undefined);
      return;
    }
    const checked = dialogRecipients({
      prefilled: prefilledTo,
      typed: toInput,
      cc: ccInput,
      bcc: bccInput,
    });
    setRecipientError(checked.error ?? null);
    if (checked.recipients) {
      const sub = editableSubject ? (subjectInput ?? subject ?? "").trim() : "";
      setSigOverride(null);
      cb({
        ...checked.recipients,
        ...(sub ? { subject: sub } : {}),
        ...(modalSig ? { signature: modalSig } : {}),
      });
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-[1px] p-4 animate-in fade-in duration-150"
      role="dialog"
      aria-modal="true"
      aria-labelledby="send-confirm-title"
      onClick={() => {
        if (!isSending) handleCloseModal();
      }}
    >
      <div
        className="w-full max-w-md rounded-xl border border-[var(--line)] bg-[var(--pane)] text-[var(--ink)] shadow-xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 py-3 border-b border-[var(--line)]">
          <div className="flex items-center gap-2">
            {isGmail ? (
              <Mail className="w-4 h-4 text-[#1a73e8]" />
            ) : (
              <MessageSquare className="w-4 h-4 text-emerald-600" />
            )}
            <h2 id="send-confirm-title" className="text-sm font-semibold">
              Are you sure you want to send?
            </h2>
          </div>
          <button
            type="button"
            onClick={handleCloseModal}
            disabled={isSending}
            aria-label="Close confirmation"
            className="p-1 rounded-md text-[var(--ink-3)] hover:text-[var(--ink)] hover:bg-[var(--selected)] cursor-pointer disabled:opacity-40"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={
                  isGmail
                    ? "inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-medium bg-blue-500/10 text-blue-600"
                    : "inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-medium bg-emerald-500/10 text-emerald-600"
                }
              >
                {channelLabel}
              </span>
              {recipient && !showFields && !lockedRecipients && (
                <span className="text-[var(--ink-2)] truncate max-w-[230px]" title={recipient}>
                  To: <strong className="text-[var(--ink)] font-medium">{recipient}</strong>
                </span>
              )}
            </div>
            {showFields && replyAllCc && replyAllCc.length > 0 && (() => {
              const currentCcLower = new Set(parseEmailList(ccInput).valid.map((a) => a.toLowerCase()));
              const isAllSelected = replyAllCc.every((a) => currentCcLower.has(a.toLowerCase()));
              const handleToggleReplyAll = () => {
                if (isAllSelected) {
                  const replyAllSet = new Set(replyAllCc.map((a) => a.toLowerCase()));
                  const remaining = parseEmailList(ccInput).valid.filter((a) => !replyAllSet.has(a.toLowerCase()));
                  setCcInput(remaining.join(", "));
                } else {
                  const merged = new Map<string, string>();
                  for (const a of parseEmailList(ccInput).valid) merged.set(a.toLowerCase(), a);
                  for (const a of replyAllCc) merged.set(a.toLowerCase(), a);
                  setCcInput([...merged.values()].join(", "));
                }
                if (recipientError) setRecipientError(null);
              };
              return (
                <button
                  type="button"
                  onClick={handleToggleReplyAll}
                  className={
                    isAllSelected
                      ? "inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-[var(--ink)] bg-[var(--ink)] text-[var(--pane)] text-[11px] font-medium cursor-pointer transition-colors"
                      : "inline-flex items-center gap-1 px-2 py-0.5 rounded-full border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] text-[var(--ink-2)] text-[11px] font-medium cursor-pointer transition-colors"
                  }
                  title={`Include ${replyAllCc.join(", ")} in Cc`}
                >
                  <ReplyAll className="w-3 h-3" />
                  <span>{isAllSelected ? "Reply All On" : `Reply All (+${replyAllCc.length})`}</span>
                </button>
              );
            })()}
          </div>

          {lockedRecipients && (
            <dl className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-2.5 space-y-1 text-[11.5px]">
              {(
                [
                  ["To", [lockedRecipients.to ?? lockedRecipients.shownTo ?? ""]],
                  ["Cc", lockedRecipients.cc],
                  ["Bcc", lockedRecipients.bcc],
                ] as const
              )
                .filter(([, list]) => list.some(Boolean))
                .map(([label, list]) => (
                  <div key={label} className="flex gap-2 min-w-0">
                    <dt className="w-7 shrink-0 font-medium text-[var(--ink-3)]">{label}</dt>
                    <dd className="min-w-0 break-words text-[var(--ink)]">{list.join(", ")}</dd>
                  </div>
                ))}
            </dl>
          )}

          {showFields && (
            <div className="space-y-2 rounded-lg border border-[var(--line)] bg-[var(--bg)] p-2.5">
              <label className="flex items-center gap-2">
                <span className="w-7 text-[11px] font-medium text-[var(--ink-3)]">To</span>
                <input
                  type="text"
                  value={toInput ?? prefilledTo}
                  onChange={(e) => {
                    setToInput(e.target.value);
                    if (recipientError) setRecipientError(null);
                  }}
                  placeholder="name@example.com"
                  className="flex-1 bg-transparent text-[11.5px] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none"
                />
              </label>
              <div className="border-t border-[var(--line)]" />
              <label className="flex items-center gap-2">
                <span className="w-7 text-[11px] font-medium text-[var(--ink-3)]">Cc</span>
                <input
                  type="text"
                  value={ccInput}
                  onChange={(e) => {
                    setCcInput(e.target.value);
                    if (recipientError) setRecipientError(null);
                  }}
                  placeholder="name@example.com, other@example.com"
                  className="flex-1 bg-transparent text-[11.5px] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none"
                />
              </label>
              <div className="border-t border-[var(--line)]" />
              <label className="flex items-center gap-2">
                <span className="w-7 text-[11px] font-medium text-[var(--ink-3)]">Bcc</span>
                <input
                  type="text"
                  value={bccInput}
                  onChange={(e) => {
                    setBccInput(e.target.value);
                    if (recipientError) setRecipientError(null);
                  }}
                  placeholder="name@example.com, other@example.com"
                  className="flex-1 bg-transparent text-[11.5px] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none"
                />
              </label>
              {editableSubject && (
                <>
                  <div className="border-t border-[var(--line)]" />
                  <label className="flex items-center gap-2">
                    <span className="w-11 text-[11px] font-medium text-[var(--ink-3)]">Subject</span>
                    <input
                      type="text"
                      value={subjectInput ?? subject ?? ""}
                      onChange={(e) => setSubjectInput(e.target.value)}
                      placeholder="Email subject"
                      className="flex-1 bg-transparent text-[11.5px] text-[var(--ink)] placeholder:text-[var(--ink-3)] focus:outline-none"
                    />
                  </label>
                </>
              )}
              {recipientError && (
                <div className="text-[11px] font-medium text-red-600 dark:text-red-400">{recipientError}</div>
              )}
            </div>
          )}

          {isGmail && (lockedRecipients?.subject || subject) && (
            <div className="text-[11.5px] text-[var(--ink-3)] truncate" title={lockedRecipients?.subject || subject}>
              {isForward ? "Subject: " : "Thread: "}
              <span className="text-[var(--ink-2)] font-medium">{lockedRecipients?.subject || subject}</span>
            </div>
          )}

          <div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-3 max-h-48 overflow-y-auto whitespace-pre-wrap text-[12.5px] leading-relaxed text-[var(--ink)]">
            {body}
            {previewSignature && (
              <div className="mt-2 pt-2 border-t border-[var(--line)]/70 text-[12px] text-[var(--ink-2)]">
                {previewSignature}
              </div>
            )}
          </div>

          {isGmail && !lockedRecipients && (
            <SignatureControl
              compact
              enabled={sigEnabled}
              text={sigText}
              suggestedText={defaultSig.suggested}
              onToggle={(next) => setSigOverride((prev) => ({ ...prev, enabled: next }))}
              onChangeText={(next) => setSigOverride((prev) => ({ ...prev, text: next }))}
            />
          )}

          {attachmentCount > 0 && (
            <div className="flex items-center gap-1.5 text-[11.5px] text-[var(--ink-2)]">
              <Paperclip className="w-3.5 h-3.5" />
              <span>
                {attachmentCount} attachment{attachmentCount === 1 ? "" : "s"} included
              </span>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 px-4 py-3 border-t border-[var(--line)] bg-[var(--bg)]/50">
          <button
            type="button"
            onClick={handleCloseModal}
            disabled={isSending}
            className="px-3 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] text-xs font-medium text-[var(--ink-2)] cursor-pointer disabled:opacity-40"
          >
            Cancel
          </button>
          {isGmail ? (
            <>
              {onSaveDraft && (
                <button
                  type="button"
                  onClick={() => handleDispatch(onSaveDraft)}
                  disabled={isSending}
                  className="px-3.5 py-1.5 rounded-lg border border-[var(--line)] bg-[var(--pane)] hover:bg-[var(--selected)] text-[var(--ink)] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                  title="Save draft directly into Gmail without sending live"
                >
                  <FileText className="w-3.5 h-3.5 text-[var(--ink-2)]" />
                  <span>Save as Draft</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => handleDispatch(onConfirm)}
                disabled={isSending}
                className="px-3.5 py-1.5 rounded-lg bg-[#1a73e8] hover:bg-[#1557b0] text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                title="Send live email directly to recipient"
              >
                <SendHorizontal className="w-3.5 h-3.5" />
                <span>{isSending ? "Sending..." : "Send Live"}</span>
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => handleDispatch(onConfirm)}
              disabled={isSending}
              className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <SendHorizontal className="w-3.5 h-3.5" />
              <span>{isSending ? "Sending..." : "Confirm & Send"}</span>
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
