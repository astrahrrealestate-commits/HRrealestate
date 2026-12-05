import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { LanguageProvider } from "@/context/LanguageContext";
import { DraftChecksBanner } from "@/components/inbox/DraftChecksBanner";
import { SendConfirmModal } from "@/components/common/SendConfirmModal";
import { DesktopReplyPanel } from "@/components/inbox/composer/DesktopReplyPanel";
import { MobileDraftSheet } from "@/components/inbox/composer/MobileDraftSheet";
import { FullEditorDialog } from "@/components/inbox/composer/FullEditorDialog";
import type { ComposerController } from "@/components/inbox/composer/useComposer";

function makeController(overrides: Partial<ComposerController> = {}): ComposerController {
  return {
    t: (_k: string, fallback?: string) => fallback ?? _k,
    className: "",
    key: "case-1",
    caseId: "case-1",
    drafts: [],
    draftPersona: undefined,
    detectedLanguage: "Dutch (detected)",
    recipientName: "A. Jansen",
    recipientPhone: undefined,
    recipientEmail: "a.jansen@gmail.com",
    subject: "Bathroom ceiling leak",
    replyAllCc: ["partner@example.nl"],
    isReply: true,
    replyingTo: null,
    onClearReplyingTo: undefined,
    draftHoldReason: null,
    sentTimestamp: undefined,
    isSent: false,
    undoSeconds: 30,
    content: "Beste mevrouw Jansen,\n\nDank voor uw bericht.",
    selectedDraftId: "gd1-0",
    activeChannel: "gmail",
    isEditingFull: false,
    setIsEditingFull: () => {},
    isDesktopExpanded: true,
    openDesktopReply: () => {},
    collapseDesktopReply: () => {},
    fullEditText: "",
    setFullEditText: () => {},
    setExpandedDraftThreadKey: () => {},
    enhancePrompt: "",
    setEnhancePrompt: () => {},
    isEnhanceOpen: true,
    setIsEnhanceOpen: () => {},
    isEnhancing: false,
    enhanceError: null,
    setEnhanceError: () => {},
    lastEnhance: null,
    setLastEnhance: () => {},
    enhanceSession: null,
    isCommittingEnhance: false,
    isPersonaModalOpen: false,
    setIsPersonaModalOpen: () => {},
    mobileOpenPopover: null,
    setMobileOpenPopover: () => {},
    recipients: {
      prefilledTo: "a.jansen@gmail.com",
      to: "a.jansen@gmail.com",
      toIsDefault: true,
      toDraft: "",
      setToDraft: () => {},
      setTo: () => {},
      cc: [],
      bcc: [],
      drafts: { cc: "", bcc: "" },
      setCopies: () => {},
      setDraft: () => {},
      showCc: true,
      setShowCc: () => {},
      showBcc: true,
      setShowBcc: () => {},
      isExpanded: true,
      setIsExpanded: () => {},
      isForward: false,
      forwardSubjectText: "",
      setForwardSubjectText: () => {},
      enterForward: () => {},
      exitForward: () => {},
      error: null,
      replyAllCc: ["partner@example.nl"],
      replyAllOn: false,
      flipReplyAll: () => {},
      setReplyAll: () => {},
      read: () => ({ shownTo: "a.jansen@gmail.com", cc: [], bcc: [] }),
    },
    desktopTextareaRef: { current: null },
    mobileExpandedTextareaRef: { current: null },
    collapsedTextareaRef: { current: null },
    enhanceTextareaRef: { current: null },
    pendingConfirm: null,
    setPendingConfirm: () => {},
    activeVoiceField: "draft",
    handleFocusField: () => {},
    isListening: false,
    voiceError: null,
    speechLang: "nl",
    setSpeechLang: () => {},
    stopListening: () => {},
    handleToggleVoice: () => {},
    effectiveDrafts: [
      {
        id: "gd1",
        version: 1,
        label: "Draft 1 (Recommended)",
        text: "Beste mevrouw Jansen,\n\nDank voor uw bericht.",
        tone: "friendly",
        channel: "gmail",
        recipientType: "tenant",
        recipientName: "A. Jansen",
        language: "nl",
        checks: [
          { id: "1", label: "Links", passed: true },
          { id: "2", label: "Claims", passed: true },
          { id: "3", label: "Substance", passed: true },
          { id: "4", label: "Language", passed: true },
          { id: "5", label: "Recipient", passed: true },
        ],
      },
      {
        id: "gd2",
        version: 1,
        label: "Draft 2 (Alternative)",
        text: "Beste A. Jansen,\n\nWe sturen vandaag een loodgieter.",
        tone: "direct",
        channel: "gmail",
        recipientType: "tenant",
        recipientName: "A. Jansen",
        language: "nl",
      },
    ],
    isTranslating: false,
    lastTranslation: null,
    setLastTranslation: () => {},
    translateNotice: null,
    editContent: () => {},
    translateContentToDutch: async () => {},
    selectDraft: () => {},
    handleRejectClick: () => {},
    handleAccept: () => {},
    handleOpenFullEdit: () => {},
    handleSaveFullEdit: () => {},
    handleSendNormal: () => {},
    handleConfirmSend: async () => {},
    hasDraft: true,
    hasPendingAiDraft: true,
    isMobileDraftsOpen: false,
    activeDraft: {
      id: "gd1",
      version: 1,
      label: "Draft 1 (Recommended)",
      text: "Beste mevrouw Jansen,\n\nDank voor uw bericht.",
      tone: "friendly",
      channel: "gmail",
      recipientType: "tenant",
      recipientName: "A. Jansen",
      language: "nl",
    },
    activeCommitments: [],
    activeChecks: [
      { id: "1", label: "Links", passed: true },
      { id: "2", label: "Claims", passed: true },
      { id: "3", label: "Substance", passed: true },
      { id: "4", label: "Language", passed: true },
      { id: "5", label: "Recipient", passed: true },
    ],
    currentSources: [],
    composeMode: "reply",
    switchComposeMode: () => {},
    canForward: true,
    draftSourceLang: "nl",
    previewLang: "nl",
    isPreviewingTranslation: false,
    previewTranslationText: null,
    previewTranslationLoading: false,
    previewTranslationFailed: false,
    handleSelectPreviewLang: async () => {},
    signatureEnabled: false,
    setSignatureEnabled: () => {},
    signatureText: "",
    setSignatureText: () => {},
    suggestedSignature: null,
    fileInputRef: { current: null },
    attachments: [],
    setAttachments: () => {},
    isUploadingAttachment: false,
    attachError: null,
    setAttachError: () => {},
    isDraggingFile: false,
    setIsDraggingFile: () => {},
    handleFilesSelected: async () => {},
    isMobileEnOpen: false,
    setIsMobileEnOpen: () => {},
    mobileEnAvailable: false,
    mobileEnglishText: null,
    mobileEnLoading: false,
    mobileEnFailed: false,
    handleToggleMobileEn: async () => {},
    handleEnhance: async () => {},
    handleCommitEnhance: async () => {},
    handleDiscardEnhance: () => {},
    handleUndoCommittedEnhance: async () => {},
    ...overrides,
  };
}

describe("upgraded email draft card", () => {
  it("renders Astra draft header, Draft 1/2, NL/EN toggle, inline To/Cc/Bcc, checks, Astra bar, and Reply/Reply all/Forward", () => {
    const html = renderToStaticMarkup(
      React.createElement(LanguageProvider, null, React.createElement(DesktopReplyPanel, { c: makeController() }))
    );
    expect(html).toContain("Astra draft");
    expect(html).toContain("Draft 1");
    expect(html).toContain("Draft 2");
    expect(html).toContain(">NL<");
    expect(html).toContain(">EN<");
    expect(html).toContain("a.jansen@gmail.com");
    expect(html).toContain("Add Cc");
    expect(html).toContain("Add Bcc");
    expect(html).toContain("Attach file");
    expect(html).toContain("5 checks passed");
    expect(html).toContain("Ask Astra to change this draft, for example: make it shorter");
    expect(html).toContain("Shorter");
    expect(html).toContain("Warmer");
    expect(html).toContain("More formal");
    expect(html).toContain("Add a deadline");
    expect(html).toContain("Approve");
    expect(html).toContain("Discard");
    expect(html).toContain("Reply all (1)");
    expect(html).toContain("Forward");
  });

  it("shows English preview banner when previewing EN translation without losing NL draft", () => {
    const html = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(DesktopReplyPanel, {
          c: makeController({
            previewLang: "en",
            isPreviewingTranslation: true,
            previewTranslationText: "Dear Ms Jansen, thank you for your message.",
          }),
        })
      )
    );
    expect(html).toContain("English preview (your Dutch draft will be sent)");
    expect(html).toContain("Dear Ms Jansen, thank you for your message.");
  });

  it("renders Add signature button for Gmail when no signature is active, and shows signature pill when enabled", () => {
    const emptySigHtml = renderToStaticMarkup(
      React.createElement(LanguageProvider, null, React.createElement(DesktopReplyPanel, { c: makeController() }))
    );
    expect(emptySigHtml).toContain("Add signature");

    const activeSigHtml = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(DesktopReplyPanel, {
          c: makeController({
            signatureEnabled: true,
            signatureText: "Harjot\n+31 6 12345678",
          }),
        })
      )
    );
    expect(activeSigHtml).toContain("Signature:");
    expect(activeSigHtml).toContain("Harjot · +31 6 12345678");
  });
});

describe("DraftChecksBanner", () => {
  it("reports partial pass count when a check fails", () => {
    const html = renderToStaticMarkup(
      React.createElement(DraftChecksBanner, {
        checks: [
          { id: "a", label: "Check A", passed: true },
          { id: "b", label: "Check B", passed: false },
        ],
      })
    );
    expect(html).toContain("1/2 checks passed");
  });
});

describe("SendConfirmModal forward mode", () => {
  it("shows Forward (Gmail) and Subject line when forwarding", () => {
    const html = renderToStaticMarkup(
      React.createElement(SendConfirmModal, {
        isOpen: true,
        channel: "gmail",
        body: "FYI",
        lockedRecipients: {
          to: "plumber@example.nl",
          cc: [],
          bcc: [],
          subject: "Fwd: Ceiling leak",
          forward: true,
        },
        onConfirm: () => {},
        onCancel: () => {},
      })
    );
    expect(html).toContain("Forward (Gmail)");
    expect(html).toContain("Subject:");
    expect(html).toContain("Fwd: Ceiling leak");
  });

  it("shows appended email signature preview in SendConfirmModal when present", () => {
    const html = renderToStaticMarkup(
      React.createElement(SendConfirmModal, {
        isOpen: true,
        channel: "gmail",
        body: "Groet",
        lockedRecipients: {
          to: "tenant@example.nl",
          cc: [],
          bcc: [],
          signature: "Harjot\n+31 6 12345678",
        },
        onConfirm: () => {},
        onCancel: () => {},
      })
    );
    expect(html).toContain("Groet");
    expect(html).toContain("--");
    expect(html).toContain("Harjot");
    expect(html).toContain("+31 6 12345678");
  });

  it("renders SignatureControl inside SendConfirmModal for unlocked Gmail (Contacts/Tenants/Ask Astra) and hides it on WhatsApp", () => {
    const gmailHtml = renderToStaticMarkup(
      React.createElement(SendConfirmModal, {
        isOpen: true,
        channel: "gmail",
        recipient: "tenant@example.nl",
        body: "Hello",
        onConfirm: () => {},
        onCancel: () => {},
      })
    );
    expect(gmailHtml).toContain("Add signature");

    const waHtml = renderToStaticMarkup(
      React.createElement(SendConfirmModal, {
        isOpen: true,
        channel: "whatsapp",
        recipient: "+31655500101",
        body: "Hoi",
        onConfirm: () => {},
        onCancel: () => {},
      })
    );
    expect(waHtml).not.toContain("Add signature");
  });
});

describe("MobileDraftSheet and FullEditorDialog signatures", () => {
  it("shows signature controls for Gmail and omits them for WhatsApp", () => {
    const gmailSheet = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(MobileDraftSheet, {
          c: makeController({
            signatureEnabled: true,
            signatureText: "Harjot\n+31 6 12345678",
          }),
        })
      )
    );
    expect(gmailSheet).toContain("Harjot · +31 6 12345678");

    const waSheet = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(MobileDraftSheet, {
          c: makeController({ activeChannel: "whatsapp" }),
        })
      )
    );
    expect(waSheet).not.toContain("Add signature");

    const gmailDialog = renderToStaticMarkup(
      React.createElement(
        LanguageProvider,
        null,
        React.createElement(FullEditorDialog, {
          c: makeController({ signatureEnabled: false }),
        })
      )
    );
    expect(gmailDialog).toContain("Add signature");
  });
});
