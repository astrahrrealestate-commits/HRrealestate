"use client";

import React, { useEffect, useRef, useState } from "react";
import type { SendRecipients } from "@/lib/emailRecipients";
import type { DraftOption } from "@/types/dashboard";
import { forgetComposerDraft, readComposerDraft, saveComposerDraft } from "@/lib/composerDrafts";
import { translateText } from "@/lib/api";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { useLanguage } from "@/context/LanguageContext";
import {
  desktopComposerMaxHeight,
  getDraftKey,
  MOBILE_COLLAPSED_MAX_HEIGHT,
  MOBILE_EXPANDED_MAX_HEIGHT,
  shouldPinComposerEnd,
  syncTextareaHeight,
} from "./composerUtils";
import { createEnhanceActions, type EnhanceContext, type EnhanceSession } from "./enhanceActions";
import { useComposerAttachments } from "./useComposerAttachments";
import { REPLY_SHORTCUT_EVENT } from "@/lib/inboxSearch";
import { useMobileEnglish } from "./useMobileEnglish";
import { useRecipients } from "./useRecipients";
import type { ComposerProps } from "./types";

interface PendingConfirm {
  mode: "accept" | "manual";
  text: string;
  channel: string;
  replyId?: string;
  attachmentIds: string[];
  /** Email only: the To / Cc / Bcc read from the reply box when he pressed send. */
  recipients?: SendRecipients;
}

/** Every piece of composer state and every action, shared by the mobile, desktop and full-editor layouts. */
export function useComposer({
  draftText = "",
  drafts = [],
  draftPersona,
  detectedLanguage = "Dutch (detected)",
  channel = "whatsapp",
  recipientName,
  recipientPhone,
  recipientEmail,
  subject,
  replyAllCc = [],
  initialReplyAll = false,
  isReply = true,
  replyingTo = null,
  onClearReplyingTo,
  onAcceptAndSend,
  onReject,
  canSend,
  threadKey,
  caseId,
  targetMessageId,
  onSendManualReply,
  onEnhanced,
  draftHoldReason = null,
  isSent: initialSent = false,
  sentTimestamp,
  className,
}: ComposerProps) {
  const { t } = useLanguage();

  const [isSent, setIsSent] = useState(initialSent);
  const [content, setContent] = useState(() => draftText || (!initialSent && drafts.length > 0 ? drafts[0]?.text : ""));
  const [selectedDraftId, setSelectedDraftId] = useState<string>(() =>
    drafts.length > 0 ? getDraftKey(drafts[0], 0) : "d1-0"
  );
  const [activeChannel, setActiveChannel] = useState<string>(channel);
  const [isEditingFull, setIsEditingFull] = useState(false);
  const [isDesktopExpanded, setIsDesktopExpanded] = useState(false);
  const [fullEditText, setFullEditText] = useState("");
  const [undoSeconds, setUndoSeconds] = useState(30);
  const [expandedDraftThreadKey, setExpandedDraftThreadKey] = useState<string | null>(null);
  const [enhancePrompt, setEnhancePrompt] = useState("");
  const [isEnhanceOpen, setIsEnhanceOpen] = useState(false);
  const [isEnhancing, setIsEnhancing] = useState(false);
  const [enhanceError, setEnhanceError] = useState<string | null>(null);
  const [enhanceSources, setEnhanceSources] = useState<string[]>([]);
  const [lastEnhance, setLastEnhance] = useState<{ from: string; to: string } | null>(null);
  const [enhancedDraftsState, setEnhancedDraftsState] = useState<{ threadKey: string; drafts: DraftOption[] } | null>(null);
  const [enhanceSession, setEnhanceSession] = useState<EnhanceSession | null>(null);
  const [isCommittingEnhance, setIsCommittingEnhance] = useState(false);
  const enhanceEpochRef = useRef(0);
  const enhanceAbortRef = useRef<AbortController | null>(null);
  const [isPersonaModalOpen, setIsPersonaModalOpen] = useState(false);
  const [mobileOpenPopover, setMobileOpenPopover] = useState<"commitments" | "sources" | null>(null);
  const desktopTextareaRef = useRef<HTMLTextAreaElement>(null);
  const mobileExpandedTextareaRef = useRef<HTMLTextAreaElement>(null);
  const collapsedTextareaRef = useRef<HTMLTextAreaElement>(null);
  const enhanceTextareaRef = useRef<HTMLTextAreaElement>(null);
  const [pendingConfirm, setPendingConfirm] = useState<PendingConfirm | null>(null);
  const typedByThread = useRef<Record<string, string>>({});
  const selectedDraftByThread = useRef<Record<string, string>>({});
  const desktopCollapsedByThread = useRef<Record<string, boolean>>({});
  const key = threadKey ?? "";
  const threadKeyRef = useRef(key);
  const isEditingFullRef = useRef(isEditingFull);
  const attach = useComposerAttachments(caseId, key);
  const { setAttachments, setAttachError, attachments } = attach;
  const recipients = useRecipients({ threadKey: key, recipientEmail, replyAllCc, initialReplyAll });

  useEffect(() => {
    threadKeyRef.current = key;
  }, [key]);

  useEffect(() => {
    isEditingFullRef.current = isEditingFull;
  }, [isEditingFull]);

  const [activeVoiceField, setActiveVoiceField] = useState<"draft" | "prompt">("draft");
  const activeVoiceFieldRef = useRef<"draft" | "prompt">("draft");
  const handleFocusField = (field: "draft" | "prompt") => {
    activeVoiceFieldRef.current = field;
    setActiveVoiceField(field);
  };

  const isDutchThread = (detectedLanguage || "").toLowerCase().includes("dutch") || drafts.some((d) => d.language === "nl");
  const {
    isListening,
    error: voiceError,
    speechLang,
    setSpeechLang,
    toggleVoiceInput,
    stopListening,
  } = useVoiceInput({
    initialLang: isDutchThread ? "nl" : "en",
    onTranscript: (liveText) => {
      if (activeVoiceFieldRef.current === "prompt") {
        setEnhancePrompt(liveText);
        setEnhanceError(null);
      } else {
        typedByThread.current[threadKeyRef.current] = liveText;
        saveComposerDraft(threadKeyRef.current, liveText);
        setContent(liveText);
        if (isEditingFullRef.current) {
          setFullEditText(liveText);
        }
      }
    },
  });

  const handleToggleVoice = (draftOverride?: string) => {
    if (activeVoiceFieldRef.current === "prompt") {
      toggleVoiceInput(enhancePrompt);
    } else {
      toggleVoiceInput(draftOverride ?? content);
    }
  };
  const effectiveDrafts =
    enhancedDraftsState && enhancedDraftsState.threadKey === key ? enhancedDraftsState.drafts : drafts;

  // The owner's own text, remembered per thread (and across a reload, ADR 0023); an incoming draft or a re-render
  // must never overwrite it.
  const [isTranslating, setIsTranslating] = useState(false);
  const [lastTranslation, setLastTranslation] = useState<{ from: string; to: string } | null>(null);
  const [translateNotice, setTranslateNotice] = useState<string | null>(null);

  // Text the AI proposed is the server's to replace with a newer draft, so only text he wrote is kept across a reload;
  // within this page visit every choice stays, as before.
  const rememberText = (threadKey: string, value: string) => {
    typedByThread.current[threadKey] = value;
    if (effectiveDrafts.some((d) => (d.text ?? "").trim() === value.trim())) forgetComposerDraft(threadKey);
    else saveComposerDraft(threadKey, value);
  };
  const editContent = (value: string) => {
    rememberText(key, value);
    setContent(value);
    setTranslateNotice(null);
  };
  // Replace the box with the Dutch for what is in it; "Undo translation" brings the original back.
  const translateContentToDutch = async () => {
    const original = content.trim();
    if (!original || isTranslating) return;
    setIsTranslating(true);
    setTranslateNotice(null);
    const result = await translateText(original, "nl");
    if (result?.text) {
      setLastTranslation({ from: content, to: result.text });
      editContent(result.text);
    } else if (result && result.language !== "en") {
      setTranslateNotice("The text does not read as English, so there is nothing to translate.");
    } else {
      setTranslateNotice("Translation is not available right now.");
    }
    setIsTranslating(false);
  };
  const selectDraft = (d: DraftOption, idx: number) => {
    const draftKey = getDraftKey(d, idx);
    selectedDraftByThread.current[key] = draftKey;
    setSelectedDraftId(draftKey);
    editContent(d.text ?? "");
    setIsSent(false);
    for (const ref of [collapsedTextareaRef, mobileExpandedTextareaRef, desktopTextareaRef]) {
      if (ref.current) ref.current.scrollTop = 0;
    }
  };
  const forgetTyped = () => {
    delete typedByThread.current[key];
    forgetComposerDraft(key);
    delete selectedDraftByThread.current[key];
    delete desktopCollapsedByThread.current[key];
  };
  const mobileEn = useMobileEnglish(content, drafts);
  const { setIsMobileEnOpen } = mobileEn;
  const handleRejectClick = () => {
    if (canSend && !canSend()) return;
    enhanceAbortRef.current?.abort();
    enhanceEpochRef.current += 1;
    setIsEnhancing(false);
    setEnhanceSession(null);
    setEnhancedDraftsState((prev) => (prev?.threadKey === key ? null : prev));
    forgetTyped();
    setExpandedDraftThreadKey(null);
    setIsMobileEnOpen(false);
    onReject?.();
  };


  // Sync the proposed draft, channel and sent status when the thread or the draft changes. `drafts` is rebuilt on
  // every render of the parent, so only its first entry (primitives) is a dependency.
  const hasDrafts = drafts.length > 0;
  const firstDraftKey = hasDrafts ? (drafts[0]?.id ? `${drafts[0].id}-0` : "d1") : "d1";
  const firstDraftText = drafts[0]?.text;
  useEffect(() => {
    enhanceAbortRef.current?.abort();
    enhanceAbortRef.current = null;
    enhanceEpochRef.current += 1;
    setIsEnhancing(false);
    setIsCommittingEnhance(false);
    setEnhanceSession(null);
    setIsSent(initialSent);
    setActiveChannel(channel);
    setAttachments([]);
    setAttachError(null);
    setEnhanceError(null);
    setEnhanceSources([]);
    setLastEnhance(null);
    const typed = typedByThread.current[key] ?? readComposerDraft(key);
    const rememberedDraft = selectedDraftByThread.current[key];
    if (!initialSent && hasDrafts) {
      setSelectedDraftId(rememberedDraft || firstDraftKey);
    }
    if (typed !== undefined && !initialSent) {
      setContent(typed);
      return;
    }
    setContent(draftText || (!initialSent && hasDrafts ? firstDraftText || "" : ""));
  }, [key, draftText, channel, hasDrafts, firstDraftKey, firstDraftText, initialSent, setAttachments, setAttachError]);

  // Auto-open on desktop when an AI draft is waiting (unless the owner collapsed it for this thread),
  // so drafts don't stay hidden in a tiny 1-line bar at the bottom.
  useEffect(() => {
    if (initialSent) {
      setIsDesktopExpanded(false);
      return;
    }
    if (desktopCollapsedByThread.current[key]) {
      setIsDesktopExpanded(false);
      return;
    }
    const threadHasDraft = Boolean(draftText) || hasDrafts;
    setIsDesktopExpanded(threadHasDraft);
    setIsEnhanceOpen(false);
  }, [key, initialSent, hasDrafts, draftText]);

  useEffect(() => {
    if (replyingTo) {
      desktopCollapsedByThread.current[key] = false;
      setIsDesktopExpanded(true);
      desktopTextareaRef.current?.focus();
    }
  }, [replyingTo, key]);

  // Handle sent state countdown
  useEffect(() => {
    let timer: NodeJS.Timeout;
    if (isSent && undoSeconds > 0) {
      timer = setInterval(() => {
        setUndoSeconds((prev) => prev - 1);
      }, 1000);
    }
    return () => clearInterval(timer);
  }, [isSent, undoSeconds]);

  // Email: the To / Cc / Bcc in the reply box, checked. Null when one is wrong: the box opens on the error instead of
  // the confirmation. WhatsApp has no fields (undefined): it always goes to the thread's own number.
  const readRecipientsForSend = (): SendRecipients | undefined | null => {
    if (activeChannel !== "gmail") return undefined;
    const chosen = recipients.read();
    if (chosen === null) {
      desktopCollapsedByThread.current[key] = false;
      setIsDesktopExpanded(true);
    }
    return chosen;
  };

  const handleAccept = () => {
    if (!content.trim()) return;
    if (canSend && !canSend()) return;
    if (!onAcceptAndSend) return;
    const chosen = readRecipientsForSend();
    if (chosen === null) return;
    const attachmentIds = attachments.map((a) => a.attachmentId);
    if (isListening) stopListening();
    setPendingConfirm({
      mode: "accept",
      text: content,
      channel: activeChannel,
      replyId: replyingTo?.id,
      attachmentIds,
      recipients: chosen,
    });
  };

  // Opening the desktop reply box clears "collapsed for this thread"; collapsing it remembers that per thread.
  const openDesktopReply = () => {
    desktopCollapsedByThread.current[key] = false;
    setIsDesktopExpanded(true);
    setTimeout(() => desktopTextareaRef.current?.focus(), 40);
  };
  const collapseDesktopReply = () => {
    desktopCollapsedByThread.current[key] = true;
    setIsDesktopExpanded(false);
  };
  // The inbox "r" shortcut opens this reply box (the latest openDesktopReply, for the thread on screen).
  const openReplyRef = useRef(openDesktopReply);
  useEffect(() => {
    openReplyRef.current = openDesktopReply;
  });
  useEffect(() => {
    const onReply = () => openReplyRef.current();
    window.addEventListener(REPLY_SHORTCUT_EVENT, onReply);
    return () => window.removeEventListener(REPLY_SHORTCUT_EVENT, onReply);
  }, []);

  const handleOpenFullEdit = () => {
    setFullEditText(content);
    setIsEditingFull(true);
  };

  const handleSaveFullEdit = () => {
    editContent(fullEditText);
    setIsEditingFull(false);
  };

  const handleSendNormal = () => {
    if (!content.trim()) return;
    if (canSend && !canSend()) return;
    if (!onSendManualReply) return;
    const chosen = readRecipientsForSend();
    if (chosen === null) return;
    const attachmentIds = attachments.map((a) => a.attachmentId);
    if (isListening) stopListening();
    setPendingConfirm({
      mode: "manual",
      text: content,
      channel: activeChannel,
      replyId: replyingTo?.id,
      attachmentIds,
      recipients: chosen,
    });
  };

  const handleConfirmSend = async (
    sendMode: "send" | "draft" = "send",
    recipients?: SendRecipients
  ) => {
    if (!pendingConfirm) return;
    const { mode, text, channel: targetChannel, replyId, attachmentIds } = pendingConfirm;
    setPendingConfirm(null);
    const isDraftSave = sendMode === "draft";
    if (mode === "accept" && onAcceptAndSend) {
      const result = await onAcceptAndSend(text, targetChannel, replyId, attachmentIds, sendMode, recipients);
      if (isDraftSave || result === "draft_saved") return;
      if (result === false || result === "unconfirmed") {
        // Refused, failed or not confirmed: his text is never dropped. It stays in the box and survives a reload.
        typedByThread.current[key] = text;
        saveComposerDraft(key, text);
        return;
      }
      forgetTyped();
      if (threadKeyRef.current !== key) return; // he opened another thread meanwhile: leave its box alone
      setExpandedDraftThreadKey(null);
      setIsMobileEnOpen(false);
      setAttachments([]);
      setIsSent(true);
      setUndoSeconds(30);
    } else if (mode === "manual" && onSendManualReply) {
      const result = await onSendManualReply(text, targetChannel, replyId, attachmentIds, sendMode, recipients);
      if (isDraftSave || result === "draft_saved") return;
      if (result === false || result === "unconfirmed") {
        typedByThread.current[key] = text;
        saveComposerDraft(key, text);
        return;
      }
      forgetTyped();
      if (threadKeyRef.current !== key) return;
      setEnhanceSession(null);
      setEnhancedDraftsState((prev) => (prev?.threadKey === key ? null : prev));
      setAttachments([]);
      setContent("");
      if (onClearReplyingTo) {
        onClearReplyingTo();
      }
      setIsSent(true);
      setUndoSeconds(30);
    }
  };

  // State 1: AI draft available or matching draft text (only if not already sent)
  const hasDraft = !isSent && (Boolean(draftText) || Boolean(content.trim() && effectiveDrafts.length > 0));
  const isMobileDraftsOpen = hasDraft && expandedDraftThreadKey === key;
  const activeDraft = effectiveDrafts.find((d, idx) => getDraftKey(d, idx) === selectedDraftId) ?? effectiveDrafts[0];
  const activeCommitments = hasDraft ? (activeDraft?.commitments ?? []) : [];
  const currentSources = React.useMemo(() => {
    if (enhanceSources && enhanceSources.length > 0) {
      return enhanceSources;
    }
    if (activeDraft?.sources && activeDraft.sources.length > 0) {
      return activeDraft.sources;
    }
    for (const d of effectiveDrafts) {
      if (d.sources && d.sources.length > 0) return d.sources;
    }
    return [];
  }, [enhanceSources, activeDraft, effectiveDrafts]);

  // Built when a handler runs (not during render), from this render's values, like an inline handler.
  const enhanceContext = (): EnhanceContext => ({
    key,
    caseId,
    targetMessageId,
    drafts,
    activeChannel,
    content,
    hasDraft,
    selectedDraftId,
    setSelectedDraftId,
    editContent,
    selectedDraftByThread,
    threadKeyRef,
    enhanceEpochRef,
    enhanceAbortRef,
    activeVoiceFieldRef,
    isListening,
    stopListening,
    enhancePrompt,
    setEnhancePrompt,
    setIsEnhancing,
    setEnhanceError,
    setEnhanceSources,
    setLastEnhance,
    enhancedDraftsState,
    setEnhancedDraftsState,
    enhanceSession,
    setEnhanceSession,
    isCommittingEnhance,
    setIsCommittingEnhance,
    onEnhanced,
  });
  const enhance = {
    handleEnhance: (instructionOverride?: string) => createEnhanceActions(enhanceContext()).handleEnhance(instructionOverride),
    handleCommitEnhance: () => createEnhanceActions(enhanceContext()).handleCommitEnhance(),
    handleDiscardEnhance: () => createEnhanceActions(enhanceContext()).handleDiscardEnhance(),
    handleUndoCommittedEnhance: () => createEnhanceActions(enhanceContext()).handleUndoCommittedEnhance(),
  };

  // Auto-grow and auto-shrink all inline reply boxes smoothly with content (Gmail-style inline sizing).
  useEffect(() => {
    const el = collapsedTextareaRef.current;
    if (!el || isMobileDraftsOpen) return;
    syncTextareaHeight(el, MOBILE_COLLAPSED_MAX_HEIGHT, shouldPinComposerEnd(el, isListening));
  }, [content, isMobileDraftsOpen, hasDraft, isListening]);

  useEffect(() => {
    const el = mobileExpandedTextareaRef.current;
    if (!el || !isMobileDraftsOpen) return;
    syncTextareaHeight(el, MOBILE_EXPANDED_MAX_HEIGHT, shouldPinComposerEnd(el, isListening));
  }, [content, isMobileDraftsOpen, hasDraft, isListening]);

  useEffect(() => {
    const el = desktopTextareaRef.current;
    if (!el || !isDesktopExpanded || isSent) return;
    const resize = () =>
      syncTextareaHeight(el, desktopComposerMaxHeight(), shouldPinComposerEnd(el, isListening));
    resize();
    window.addEventListener("resize", resize);
    return () => window.removeEventListener("resize", resize);
  }, [content, isDesktopExpanded, isSent, hasDraft, activeChannel, isListening]);

  useEffect(() => {
    syncTextareaHeight(enhanceTextareaRef.current, 120, isListening && activeVoiceField === "prompt");
  }, [enhancePrompt, isListening, activeVoiceField, isDesktopExpanded, isMobileDraftsOpen]);

  return {
    t,
    className,
    key,
    caseId,
    drafts,
    draftPersona,
    detectedLanguage,
    recipientName,
    recipientPhone,
    recipientEmail,
    subject,
    replyAllCc,
    isReply,
    replyingTo,
    onClearReplyingTo,
    draftHoldReason,
    sentTimestamp,
    isSent,
    undoSeconds,
    content,
    selectedDraftId,
    activeChannel,
    isEditingFull,
    setIsEditingFull,
    isDesktopExpanded,
    openDesktopReply,
    collapseDesktopReply,
    fullEditText,
    setFullEditText,
    setExpandedDraftThreadKey,
    enhancePrompt,
    setEnhancePrompt,
    isEnhanceOpen,
    setIsEnhanceOpen,
    isEnhancing,
    enhanceError,
    setEnhanceError,
    lastEnhance,
    setLastEnhance,
    enhanceSession,
    isCommittingEnhance,
    isPersonaModalOpen,
    setIsPersonaModalOpen,
    mobileOpenPopover,
    setMobileOpenPopover,
    recipients,
    desktopTextareaRef,
    mobileExpandedTextareaRef,
    collapsedTextareaRef,
    enhanceTextareaRef,
    pendingConfirm,
    setPendingConfirm,
    activeVoiceField,
    handleFocusField,
    isListening,
    voiceError,
    speechLang,
    setSpeechLang,
    stopListening,
    handleToggleVoice,
    effectiveDrafts,
    isTranslating,
    lastTranslation,
    setLastTranslation,
    translateNotice,
    editContent,
    translateContentToDutch,
    selectDraft,
    handleRejectClick,
    handleAccept,
    handleOpenFullEdit,
    handleSaveFullEdit,
    handleSendNormal,
    handleConfirmSend,
    hasDraft,
    isMobileDraftsOpen,
    activeDraft,
    activeCommitments,
    currentSources,
    ...attach,
    ...mobileEn,
    ...enhance,
  };
}

export type ComposerController = ReturnType<typeof useComposer>;
