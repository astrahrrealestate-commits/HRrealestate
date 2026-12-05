import type { Dispatch, MutableRefObject, SetStateAction } from "react";
import { commitEnhancedDraft, enhanceThreadDraft, undoEnhancedDraft } from "@/lib/api";
import type { DraftCheck, DraftOption } from "@/types/dashboard";
import { getDraftKey } from "./composerUtils";

export interface EnhanceSession {
  threadKey: string;
  status: "preview" | "applied";
  fromContent: string;
  fromDraftId: string;
  fromDrafts: DraftOption[] | null;
  toVariants: string[];
  toCommitments: string[];
}

export interface EnhanceContext {
  key: string;
  caseId?: string;
  targetMessageId?: string;
  drafts: DraftOption[];
  activeChannel: string;
  content: string;
  hasDraft: boolean;
  selectedDraftId: string;
  setSelectedDraftId: Dispatch<SetStateAction<string>>;
  editContent: (value: string) => void;
  selectedDraftByThread: MutableRefObject<Record<string, string>>;
  threadKeyRef: MutableRefObject<string>;
  enhanceEpochRef: MutableRefObject<number>;
  enhanceAbortRef: MutableRefObject<AbortController | null>;
  activeVoiceFieldRef: MutableRefObject<"draft" | "prompt">;
  isListening: boolean;
  stopListening: () => void;
  enhancePrompt: string;
  setEnhancePrompt: Dispatch<SetStateAction<string>>;
  setIsEnhancing: Dispatch<SetStateAction<boolean>>;
  setEnhanceError: Dispatch<SetStateAction<string | null>>;
  setEnhanceSources: Dispatch<SetStateAction<string[]>>;
  setLastEnhance: Dispatch<SetStateAction<{ from: string; to: string } | null>>;
  enhancedDraftsState: { threadKey: string; drafts: DraftOption[] } | null;
  setEnhancedDraftsState: Dispatch<SetStateAction<{ threadKey: string; drafts: DraftOption[] } | null>>;
  enhanceSession: EnhanceSession | null;
  setEnhanceSession: Dispatch<SetStateAction<EnhanceSession | null>>;
  isCommittingEnhance: boolean;
  setIsCommittingEnhance: Dispatch<SetStateAction<boolean>>;
  onEnhanced?: () => void;
}

/**
 * "Enhance" / "Create AI Draft": asks the server for new variants, previews them over the saved draft, and keeps,
 * discards or undoes them. Built on every render, so each handler sees that render's state (as inline handlers do).
 */
export function createEnhanceActions(ctx: EnhanceContext) {
  const {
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
  } = ctx;

  const buildEnhancedDraftOptions = (
    variants: string[],
    draftVersion: number | null | undefined,
    commitmentsByVariant: string[][] | undefined,
    checksByVariant: DraftCheck[][] | undefined,
    fallbackCommitments: string[] | undefined,
    fallbackDraft: DraftOption | undefined
  ): DraftOption[] =>
    variants.map((text, idx) => ({
      id: `${activeChannel === "whatsapp" ? "wd" : "gd"}${idx + 1}`,
      version: draftVersion ?? (fallbackDraft?.version ?? 0) + 1,
      label: idx === 0 ? "Draft 1 (Recommended)" : "Draft 2 (Alternative)",
      channel: activeChannel === "whatsapp" ? "whatsapp" : "gmail",
      text,
      tone: fallbackDraft?.tone ?? "direct",
      recipientType: fallbackDraft?.recipientType ?? "tenant",
      recipientName: fallbackDraft?.recipientName ?? "",
      commitments: commitmentsByVariant?.[idx] ?? fallbackCommitments,
      checks: checksByVariant?.[idx] ?? fallbackDraft?.checks,
    }));

  const restorePreviousDraftState = (session: EnhanceSession) => {
    if (session.fromDrafts) {
      setEnhancedDraftsState({ threadKey: key, drafts: session.fromDrafts });
    } else {
      setEnhancedDraftsState((prev) => (prev?.threadKey === key ? null : prev));
    }
    selectedDraftByThread.current[key] = session.fromDraftId;
    setSelectedDraftId(session.fromDraftId);
    editContent(session.fromContent);
    setEnhanceSession(null);
    setLastEnhance(null);
  };

  const handleEnhance = async (instructionOverride?: string) => {
    const rawInstruction = (instructionOverride ?? enhancePrompt).trim();
    const instruction =
      rawInstruction ||
      (hasDraft
        ? "Improve clarity, tone, and completeness while keeping all facts accurate."
        : "Draft a helpful, professional reply based on this message and thread context.");
    const targetCaseId = caseId || key;
    if (!targetCaseId) return;
    if (isListening && activeVoiceFieldRef.current === "prompt") stopListening();

    enhanceAbortRef.current?.abort();
    const controller = new AbortController();
    enhanceAbortRef.current = controller;
    enhanceEpochRef.current += 1;
    const reqEpoch = enhanceEpochRef.current;
    const reqThreadKey = key;
    const existingPreview = enhanceSession?.threadKey === key ? enhanceSession : null;
    const baselineContent = existingPreview ? existingPreview.fromContent : content;
    const baselineDraftId = existingPreview ? existingPreview.fromDraftId : selectedDraftId;
    const baselineDrafts = existingPreview
      ? existingPreview.fromDrafts
      : enhancedDraftsState?.threadKey === key
        ? enhancedDraftsState.drafts
        : null;
    const previewMode = hasDraft;

    setIsEnhancing(true);
    setEnhanceError(null);
    const res = await enhanceThreadDraft(
      targetCaseId,
      {
        instruction,
        current_text: content,
        message_id: targetMessageId,
        preview: previewMode,
      },
      controller.signal
    );
    if (threadKeyRef.current !== reqThreadKey || enhanceEpochRef.current !== reqEpoch) {
      return;
    }
    setIsEnhancing(false);
    if (!res.ok || !res.draftText) {
      setEnhanceError(res.problem || "Could not enhance draft.");
      return;
    }
    const nextVariants = res.variants.length > 0 ? res.variants : [res.draftText];
    const nextDrafts = buildEnhancedDraftOptions(
      nextVariants,
      res.draftVersion,
      res.commitmentsByVariant,
      res.checksByVariant,
      res.commitments,
      drafts[0]
    );
    const firstKey = getDraftKey(nextDrafts[0], 0);
    setEnhancedDraftsState({ threadKey: key, drafts: nextDrafts });
    selectedDraftByThread.current[key] = firstKey;
    setSelectedDraftId(firstKey);
    editContent(nextVariants[0]);
    setLastEnhance({ from: baselineContent, to: nextVariants[0] });
    setEnhanceSources(res.sourcesUsed ?? []);
    setEnhanceSession({
      threadKey: key,
      status: res.preview ? "preview" : "applied",
      fromContent: baselineContent,
      fromDraftId: baselineDraftId,
      fromDrafts: baselineDrafts,
      toVariants: nextVariants,
      toCommitments: res.rawCommitments ?? res.commitments ?? [],
    });
    if (!instructionOverride) setEnhancePrompt("");
    if (!res.preview) {
      onEnhanced?.();
    }
  };

  const handleCommitEnhance = async () => {
    const session = enhanceSession?.threadKey === key ? enhanceSession : null;
    const targetCaseId = caseId || key;
    if (!session || session.status !== "preview" || !targetCaseId || isCommittingEnhance) return;
    const reqThreadKey = key;
    const reqEpoch = enhanceEpochRef.current;
    const editedFirst = content.trim() ? content : session.toVariants[0];
    const variantsToSave =
      session.toVariants.length > 1
        ? [editedFirst, ...session.toVariants.slice(1)]
        : [editedFirst];
    setIsCommittingEnhance(true);
    setEnhanceError(null);
    const res = await commitEnhancedDraft(targetCaseId, {
      variants: variantsToSave,
      commitments: session.toCommitments,
    });
    if (threadKeyRef.current !== reqThreadKey || enhanceEpochRef.current !== reqEpoch) return;
    setIsCommittingEnhance(false);
    if (!res.ok) {
      setEnhanceError(res.problem || "Could not save enhanced draft.");
      return;
    }
    const nextVariants = res.variants.length > 0 ? res.variants : variantsToSave;
    const updatedDrafts = buildEnhancedDraftOptions(
      nextVariants,
      res.draftVersion,
      res.commitmentsByVariant,
      res.checksByVariant,
      res.commitments,
      drafts[0]
    );
    setEnhancedDraftsState({ threadKey: key, drafts: updatedDrafts });
    setEnhanceSession({ ...session, status: "applied", toVariants: nextVariants });
    onEnhanced?.();
  };

  const handleDiscardEnhance = () => {
    const session = enhanceSession?.threadKey === key ? enhanceSession : null;
    if (!session || session.status !== "preview") return;
    restorePreviousDraftState(session);
  };

  const handleUndoCommittedEnhance = async () => {
    const session = enhanceSession?.threadKey === key ? enhanceSession : null;
    const targetCaseId = caseId || key;
    if (!session || !targetCaseId || isCommittingEnhance) return;
    const reqThreadKey = key;
    const reqEpoch = enhanceEpochRef.current;
    setIsCommittingEnhance(true);
    setEnhanceError(null);
    const res = await undoEnhancedDraft(targetCaseId);
    if (threadKeyRef.current !== reqThreadKey || enhanceEpochRef.current !== reqEpoch) return;
    setIsCommittingEnhance(false);
    if (!res.ok) {
      setEnhanceError(res.problem || "Could not undo enhancement.");
      return;
    }
    restorePreviousDraftState(session);
    onEnhanced?.();
  };

  return { handleEnhance, handleCommitEnhance, handleDiscardEnhance, handleUndoCommittedEnhance };
}
