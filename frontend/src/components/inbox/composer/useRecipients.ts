"use client";

import { useState } from "react";
import { addressIn, type SendRecipients } from "@/lib/emailRecipients";
import { addAddresses, hasReplyAll, readRecipientFields, toggleReplyAll } from "@/lib/recipientFields";

interface RecipientsInput {
  threadKey: string;
  recipientEmail?: string;
  replyAllCc: string[];
  initialReplyAll: boolean;
}

export type CopyField = "cc" | "bcc";

/**
 * To / Cc / Bcc of the email reply or forward, shown and edited in the reply box itself (Gmail-style) and checked
 * before the send confirmation opens.
 */
export function useRecipients({ threadKey, recipientEmail, replyAllCc, initialReplyAll }: RecipientsInput) {
  const prefilledTo = addressIn(recipientEmail);
  const [typedTo, setTypedTo] = useState<string | null>(null); // null: untouched, the thread's own address is used
  const [toDraft, setToDraft] = useState("");
  const [cc, setCc] = useState<string[]>(() => (initialReplyAll ? [...replyAllCc] : []));
  const [bcc, setBcc] = useState<string[]>([]);
  const [drafts, setDrafts] = useState<Record<CopyField, string>>({ cc: "", bcc: "" });
  const [showBcc, setShowBcc] = useState(false);
  const [showCc, setShowCc] = useState(false);
  const [isExpanded, setIsExpanded] = useState(false);
  const [isForward, setIsForward] = useState(false);
  const [forwardSubjectText, setForwardSubjectText] = useState("");
  const [error, setError] = useState<string | null>(null);

  // A new thread, or Reply vs Reply all on a message, starts the fields again.
  const resetKey = `${threadKey}|${initialReplyAll}`;
  const [seenKey, setSeenKey] = useState(resetKey);
  if (seenKey !== resetKey) {
    setSeenKey(resetKey);
    setTypedTo(null);
    setToDraft("");
    setCc(initialReplyAll ? [...replyAllCc] : []);
    setBcc([]);
    setDrafts({ cc: "", bcc: "" });
    setShowBcc(false);
    setShowCc(false);
    setIsExpanded(false);
    setIsForward(false);
    setForwardSubjectText("");
    setError(null);
  }

  const to = isForward ? (typedTo ?? "") : (typedTo ?? prefilledTo);
  const toIsDefault = !isForward && typedTo === null;
  const replyAllOn = !isForward && hasReplyAll(cc, replyAllCc);

  const setTo = (value: string) => {
    setTypedTo(value.trim());
    setError(null);
  };
  const setCopies = (field: CopyField, list: string[]) => {
    (field === "cc" ? setCc : setBcc)(list);
    setError(null);
  };
  const setDraft = (field: CopyField, text: string) => {
    setDrafts((prev) => ({ ...prev, [field]: text }));
    setError(null);
  };
  const flipReplyAll = () => {
    setCc((prev) => toggleReplyAll(prev, replyAllCc));
    setError(null);
  };
  const setReplyAll = (enabled: boolean) => {
    setCc((prev) => {
      const currentlyOn = hasReplyAll(prev, replyAllCc);
      if (enabled === currentlyOn) return prev;
      return toggleReplyAll(prev, replyAllCc);
    });
    setError(null);
  };
  const enterForward = (subjectValue: string) => {
    setIsForward(true);
    setTypedTo("");
    setToDraft("");
    setCc([]);
    setBcc([]);
    setDrafts({ cc: "", bcc: "" });
    setForwardSubjectText(subjectValue);
    setIsExpanded(true);
    setError(null);
  };
  const exitForward = (replyAllEnabled = false) => {
    setIsForward(false);
    setTypedTo(null);
    setToDraft("");
    setCc(replyAllEnabled ? [...replyAllCc] : []);
    setBcc([]);
    setDrafts({ cc: "", bcc: "" });
    setForwardSubjectText("");
    setError(null);
  };

  /** What goes to the send API, counting text still in the inputs (as Gmail does); null and an error when wrong. */
  const read = (): SendRecipients | null => {
    const typedNow = toDraft.trim() ? toDraft.trim() : typedTo;
    const checked = readRecipientFields({
      prefilled: isForward ? "" : prefilledTo,
      typedTo: isForward ? (typedNow ?? "") : typedNow,
      cc: addAddresses(cc, drafts.cc),
      bcc: addAddresses(bcc, drafts.bcc),
    });
    if (!checked.recipients) {
      setError(checked.error ?? "Check the recipients.");
      setIsExpanded(true);
      return null;
    }
    if (isForward) {
      const cleanSub = forwardSubjectText.trim();
      if (!cleanSub) {
        setError("Enter a subject for the forwarded email.");
        setIsExpanded(true);
        return null;
      }
      setError(null);
      return { ...checked.recipients, forward: true, subject: cleanSub };
    }
    setError(null);
    return checked.recipients;
  };

  return {
    prefilledTo,
    to,
    toIsDefault,
    toDraft,
    setToDraft,
    setTo,
    cc,
    bcc,
    drafts,
    setCopies,
    setDraft,
    showCc: showCc || cc.length > 0,
    setShowCc,
    showBcc: showBcc || bcc.length > 0,
    setShowBcc,
    isExpanded,
    setIsExpanded,
    isForward,
    forwardSubjectText,
    setForwardSubjectText,
    enterForward,
    exitForward,
    error,
    replyAllCc,
    replyAllOn,
    flipReplyAll,
    setReplyAll,
    read,
  };
}

export type RecipientsController = ReturnType<typeof useRecipients>;
