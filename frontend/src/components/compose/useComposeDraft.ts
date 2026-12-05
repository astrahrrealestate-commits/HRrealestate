"use client";

import { useEffect, useRef, useState } from "react";
import { discardDraft, getInboxSignature, saveComposeDraft, sendDraft, translateText, updateDraft } from "@/lib/api";
import { addressIn, type SendRecipients } from "@/lib/emailRecipients";
import { canAutosave, type ComposeInitial } from "@/lib/composeWindows";
import { addAddresses, readRecipientFields } from "@/lib/recipientFields";

export const DRAFTS_CHANGED_EVENT = "estateos:drafts-changed";
const AUTOSAVE_MS = 1500;

type SaveState = "idle" | "saving" | "saved" | "error";
type CopyField = "cc" | "bcc";

const validOnly = (list: string[]) => list.filter((a) => Boolean(addressIn(a)));
const announceDraftsChanged = () => {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(DRAFTS_CHANGED_EVENT));
};

/**
 * One compose window: fields, autosave to EstateOS Drafts, and send through the Drafts send path (`app.sender`, after
 * his click). Saves are serialized so typing never creates two drafts.
 */
export function useComposeDraft(initial: ComposeInitial) {
  const [to, setToState] = useState(initial.to ?? "");
  const [toDraft, setToDraft] = useState("");
  const [cc, setCc] = useState<string[]>(initial.cc ?? []);
  const [bcc, setBcc] = useState<string[]>(initial.bcc ?? []);
  const [copyDrafts, setCopyDrafts] = useState<Record<CopyField, string>>({ cc: "", bcc: "" });
  const [showCc, setShowCc] = useState((initial.cc ?? []).length > 0);
  const [showBcc, setShowBcc] = useState((initial.bcc ?? []).length > 0);
  const [subject, setSubjectState] = useState(initial.subject ?? "");
  const [body, setBodyState] = useState(initial.body ?? "");
  const [draftId, setDraftId] = useState<string | undefined>(initial.draftId);
  const [saveState, setSaveState] = useState<SaveState>(initial.draftId ? "saved" : "idle");
  const [error, setError] = useState<string | null>(null);
  const [isSending, setIsSending] = useState(false);
  const [pendingSend, setPendingSend] = useState<SendRecipients | null>(null);
  const [isTranslating, setIsTranslating] = useState(false);
  const [undoTranslation, setUndoTranslation] = useState<string | null>(null);
  const [revision, setRevision] = useState(0); // bumps on every edit; autosave follows it
  const [signatureEnabled, setSignatureEnabled] = useState(false);
  const [signatureText, setSignatureText] = useState("");
  const [suggestedSignature, setSuggestedSignature] = useState<string | null>(null);
  const signatureTouchedRef = useRef(false);

  useEffect(() => {
    let active = true;
    void getInboxSignature().then((sig) => {
      if (!active || !sig) return;
      setSuggestedSignature(sig.suggestedSignature ?? null);
      if (signatureTouchedRef.current) return;
      setSignatureText(sig.emailSignature ?? "");
      setSignatureEnabled(sig.signatureEnabled && Boolean(sig.emailSignature?.trim()));
    });
    return () => {
      active = false;
    };
  }, []);

  const toggleSignature = (next: boolean) => {
    signatureTouchedRef.current = true;
    setSignatureEnabled(next);
  };
  const changeSignatureText = (next: string) => {
    signatureTouchedRef.current = true;
    setSignatureText(next);
  };

  const draftIdRef = useRef(draftId);
  const savingRef = useRef<Promise<string | undefined> | null>(null);
  const [savedRevision, setSavedRevision] = useState(initial.draftId ? 0 : -1);

  const touched = () => {
    setRevision((r) => r + 1);
    setError(null);
  };
  const setTo = (value: string) => {
    setToState(value.trim());
    touched();
  };
  const setCopies = (field: CopyField, list: string[]) => {
    (field === "cc" ? setCc : setBcc)(list);
    touched();
  };
  const setCopyDraft = (field: CopyField, text: string) => setCopyDrafts((prev) => ({ ...prev, [field]: text }));
  const setSubject = (value: string) => {
    setSubjectState(value);
    touched();
  };
  const setBody = (value: string) => {
    setBodyState(value);
    setUndoTranslation(null);
    touched();
  };

  /** The fields as the Drafts API takes them: text still in an input counts, invalid chips are left out. */
  const snapshot = () => {
    const toNow = addressIn(toDraft.trim()) ? toDraft.trim() : to;
    return {
      to: toNow,
      cc: validOnly(addAddresses(cc, copyDrafts.cc)),
      bcc: validOnly(addAddresses(bcc, copyDrafts.bcc)),
      subject: subject.trim(),
      body: body.trim(),
    };
  };

  /** Saves now (create once, then update). Returns the draft id, or undefined when it cannot be kept yet. */
  const save = async (): Promise<string | undefined> => {
    if (savingRef.current) await savingRef.current; // one save at a time
    const fields = snapshot();
    if (!canAutosave(fields)) return draftIdRef.current;
    const atRevision = revision;
    const run = (async () => {
      setSaveState("saving");
      const res = draftIdRef.current
        ? await updateDraft(draftIdRef.current, fields)
        : await saveComposeDraft({ ...fields, subject: fields.subject });
      if (!res.ok) {
        setSaveState("error");
        setError(res.error);
        return draftIdRef.current;
      }
      draftIdRef.current = res.item.id;
      setDraftId(res.item.id);
      setSavedRevision(atRevision);
      setSaveState("saved");
      announceDraftsChanged();
      return res.item.id;
    })();
    savingRef.current = run;
    try {
      return await run;
    } finally {
      if (savingRef.current === run) savingRef.current = null;
    }
  };

  // Autosave a moment after he stops typing (the latest save, which reads the latest fields).
  const saveRef = useRef(save);
  useEffect(() => {
    saveRef.current = save;
  });
  useEffect(() => {
    if (revision === 0 || revision === savedRevision || isSending) return;
    const timer = setTimeout(() => void saveRef.current(), AUTOSAVE_MS);
    return () => clearTimeout(timer);
  }, [revision, savedRevision, isSending]);

  const hasContent = Boolean(body.trim() || subject.trim() || to || cc.length || bcc.length);
  const isDirty = revision !== savedRevision && revision > 0;

  /** Checks the fields and opens the send confirmation; an error is shown in the window instead. */
  const requestSend = () => {
    const toNow = toDraft.trim() || to;
    const checked = readRecipientFields({
      prefilled: "",
      typedTo: toNow,
      cc: addAddresses(cc, copyDrafts.cc),
      bcc: addAddresses(bcc, copyDrafts.bcc),
    });
    if (!checked.recipients) {
      setError(checked.error ?? "Check the recipients.");
      return;
    }
    if (!body.trim()) {
      setError("Write a message first.");
      return;
    }
    const cleanSig = signatureEnabled ? signatureText.trim() : "";
    setPendingSend(cleanSig ? { ...checked.recipients, signature: cleanSig } : checked.recipients);
  };

  /** After his confirm click: save the latest text, then send it. True when it was queued. */
  const confirmSend = async (): Promise<boolean> => {
    const recipients = pendingSend;
    if (!recipients || isSending) return false;
    setIsSending(true);
    setError(null);
    try {
      const id = await save();
      if (!id) {
        setError("The draft could not be saved, so it was not sent.");
        return false;
      }
      const res = await sendDraft(id, {
        body: body.trim(),
        to: recipients.to,
        cc: recipients.cc,
        bcc: recipients.bcc,
        ...(subject.trim() ? { subject: subject.trim() } : {}),
        signature: recipients.signature ?? null,
      });
      if (!res.ok) {
        setError(res.error ?? "Could not send.");
        return false;
      }
      announceDraftsChanged();
      return true;
    } finally {
      setIsSending(false);
      setPendingSend(null);
    }
  };

  const discard = async (): Promise<boolean> => {
    if (!draftIdRef.current) return true;
    const ok = await discardDraft(draftIdRef.current);
    if (!ok) setError("Could not discard the draft.");
    else announceDraftsChanged();
    return ok;
  };

  const translateToDutch = async () => {
    const original = body;
    if (!original.trim() || isTranslating) return;
    setIsTranslating(true);
    try {
      const res = await translateText(original.trim(), "nl");
      if (res?.text) {
        setBody(res.text);
        setUndoTranslation(original);
      } else {
        setError("Translation is not available right now.");
      }
    } finally {
      setIsTranslating(false);
    }
  };
  const undoTranslate = () => {
    if (undoTranslation === null) return;
    setBody(undoTranslation);
  };

  return {
    to,
    setTo,
    toDraft,
    setToDraft,
    cc,
    bcc,
    copyDrafts,
    setCopies,
    setCopyDraft,
    showCc: showCc || cc.length > 0,
    setShowCc,
    showBcc: showBcc || bcc.length > 0,
    setShowBcc,
    subject,
    setSubject,
    body,
    setBody,
    draftId,
    saveState,
    error,
    setError,
    isDirty,
    hasContent,
    canKeep: canAutosave(snapshot()),
    save,
    isSending,
    pendingSend,
    cancelSend: () => setPendingSend(null),
    requestSend,
    confirmSend,
    discard,
    isTranslating,
    translateToDutch,
    canUndoTranslation: undoTranslation !== null,
    undoTranslate,
    signatureEnabled,
    signatureText,
    suggestedSignature,
    toggleSignature,
    changeSignatureText,
  };
}

export type ComposeDraftController = ReturnType<typeof useComposeDraft>;
