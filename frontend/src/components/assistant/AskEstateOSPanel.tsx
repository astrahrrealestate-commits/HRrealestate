"use client";

import { sendOutcome } from "@/lib/delivery";
import { formatEtaLabel } from "@/lib/askStatus";
import type { SendRecipients } from "@/lib/emailRecipients";
import React, { useState, useEffect, useRef } from "react";
import {
  Calendar,
  Sparkles,
  ArrowLeft,
  CheckCircle2,
  Wrench,
  Clock,
  CornerDownRight,
  Check,
  MessageSquare,
  Mail,
  SendHorizontal,
  ExternalLink,
  Loader2,
  Maximize2,
  Minimize2,
  FileText,
  PanelLeft,
  Plus,
  Pin,
  Trash2,
  UserRound,
  UserCheck,
  ArrowUp,
  Mic,
  Square,
  X,
  Home,
  Search,
  Pencil,
  Building2,
  CircleDollarSign,
  Brain,
  Database,
  Globe,
  ChevronDown,
  ChevronUp,
  Layers,
  ReplyAll,
} from "lucide-react";
import Image from "next/image";
import { useRouter } from "next/navigation";
import { cn } from "@/lib/utils";
import { approveInboxDraft, approveStandingRule, AssistantCard, PreviewCardData, updateAgentConversation } from "@/lib/api";
import { formatShortDate } from "@/lib/clock";
import { AstraIcon, AstraWordmark } from "@/components/ui/AstraBrand";
import { AstraCharacter } from "@/components/assistant/AstraCharacter";
import { VoiceWaveform } from "@/components/assistant/VoiceWaveform";
import { SendConfirmModal } from "@/components/common/SendConfirmModal";

export interface AssistantAction {
  label: string;
  isPrimary?: boolean;
  actionType: string;
  payload?: any;
}

export interface AssistantMessage {
  id: string;
  sender: "user" | "assistant";
  timestamp: string;
  text: string;
  readSource?: string;
  facts?: Array<{ label: string; value: string; isAlert?: boolean }>;
  draftBlock?: {
    channel: "whatsapp" | "gmail";
    to: string;
    body: string;
  };
  steps?: string[];
  sources?: AnswerSource[];
  previewCard?: PreviewCardData | null;
  previewCards?: PreviewCardData[];
  cards?: AssistantCard[];
  debugInfo?: {
    pipeline_stage: string;
    fallback_reason?: string | null;
  } | null;
  actions?: AssistantAction[];
  suggestedPrompts?: string[];
}

import { useSuperAgent } from "@/context/SuperAgentContext";
import { sourceChips, trustTag, type AnswerSource } from "@/lib/sources";
import { useVoiceInput } from "@/hooks/useVoiceInput";
import { TranslationToggle } from "@/components/inbox/TranslationToggle";
import { useLanguage } from "@/context/LanguageContext";
import { useAuth } from "@/context/AuthContext";
import { useAppTheme, useUserPreferences } from "@/lib/userPreferences";
import { BACKEND_BASE_URL, apiFetch } from "@/lib/backend";
import { ResizeHandle, usePersistedPaneSize } from "@/components/ui/ResizableSplit";

interface AskEstateOSPanelProps {
  isOpen?: boolean;
  onClose?: () => void;
  currentPageName?: string;
  selectedContext?: string;
  onActionTriggered?: (actionType: string, payload?: any) => void;
  persistentShell?: boolean;
}

export function AskEstateOSPanel({
  isOpen: propIsOpen,
  onClose: propOnClose,
  currentPageName: propPageName,
  selectedContext: propContext,
  onActionTriggered,
  persistentShell = false,
}: AskEstateOSPanelProps) {
  const router = useRouter();
  const superAgent = useSuperAgent();
  const { t, language } = useLanguage();
  const { user } = useAuth();
  const userPrefs = useUserPreferences(user?.email);
  const effectiveUserName = (userPrefs.displayName || user?.name || "Harjot").trim();
  const firstUserName = effectiveUserName.split(/\s+/)[0] || "Harjot";
  const userAvatarUrl = userPrefs.avatarDataUrl;
  const isOpen = propIsOpen !== undefined ? propIsOpen : superAgent.isOpen;
  const onClose = propOnClose || (() => superAgent.setIsOpen(false));
  const hasActiveItemContext = Boolean(superAgent.activeDrawerInfo && superAgent.selectedContext);
  const currentPageName =
    (hasActiveItemContext && superAgent.currentPageName) ||
    propPageName ||
    superAgent.bridgePageName ||
    superAgent.currentPageName ||
    "Today";
  const selectedContext =
    (hasActiveItemContext
      ? superAgent.selectedContext
      : propContext || superAgent.bridgeSelectedContext || superAgent.selectedContext) ||
    "The whole page";
  const panelMode = superAgent.panelMode || "center";
  const togglePanelMode = superAgent.togglePanelMode;
  const activeDrawerInfo = superAgent.activeDrawerInfo;


  const [inputQuery, setInputQuery] = useState("");
  const isTyping = superAgent.isTyping;
  const isFullScreen = superAgent.isFullScreen;
  const setIsFullScreen = superAgent.setIsFullScreen;
  const {
    size: agentWidth,
    applyDelta: resizeAgentBy,
    commitSize: commitAgentSize,
    resetSize: resetAgentSize,
  } = usePersistedPaneSize("estateos_agent_width_v2", 480, 340, 760);

  useEffect(() => {
    if (!persistentShell) return;
    superAgent.setDockWidthPx(isOpen && !isFullScreen ? agentWidth + 10 : 0);
  }, [persistentShell, isOpen, isFullScreen, agentWidth, superAgent.setDockWidthPx]);
  const [showFewerSuggestions, setShowFewerSuggestions] = useState(false);
  const { resolved: appTheme } = useAppTheme();
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);

  const isDark = appTheme === "dark";
  const {
    isListening,
    error: voiceError,
    setSpeechLang,
    startListening,
    stopListening,
    toggleVoiceInput: toggleVoice,
  } = useVoiceInput({
    initialLang: language,
    onTranscript: (text) => setInputQuery(text),
  });

  // Always keep voice recognition language synced with Preferred Language in Settings
  useEffect(() => {
    setSpeechLang(language);
  }, [language, setSpeechLang]);

  const [sendingCardId, setSendingCardId] = useState<string | null>(null);
  const liveSteps = superAgent.liveSteps;
  const liveStatus = superAgent.liveStatus;
  const [nowTickMs, setNowTickMs] = useState<number>(0);
  const [expandedSourcesMsgIds, setExpandedSourcesMsgIds] = useState<Set<string>>(new Set());
  const [showCompanionStage, setShowCompanionStage] = useState<boolean>(false);
  const [voiceStageOpen, setVoiceStageOpen] = useState<boolean>(false);
  const wasListeningRef = useRef<boolean>(false);
  const [editingDraftCards, setEditingDraftCards] = useState<Set<string>>(new Set());
  const [editingDraftBodies, setEditingDraftBodies] = useState<Record<string, string>>({});
  const [activeOtherMsgId, setActiveOtherMsgId] = useState<string | null>(null);
  const [otherInputText, setOtherInputText] = useState<string>("");

  useEffect(() => {
    if (isListening) {
      wasListeningRef.current = true;
      return;
    }
    if (wasListeningRef.current || voiceError) {
      wasListeningRef.current = false;
      setVoiceStageOpen(false);
    }
  }, [isListening, voiceError]);

  const toggleVoiceInput = () => {
    if (voiceStageOpen || isListening) {
      stopListening();
      setVoiceStageOpen(false);
    } else {
      setVoiceStageOpen(true);
      toggleVoice(inputQuery, language);
      setTimeout(() => inputRef.current?.focus(), 60);
    }
  };

  const toggleSources = (msgId: string) => {
    setExpandedSourcesMsgIds((prev) => {
      const next = new Set(prev);
      if (next.has(msgId)) next.delete(msgId);
      else next.add(msgId);
      return next;
    });
  };

  useEffect(() => {
    if (!isTyping || liveStatus.etaSeconds === null) {
      return;
    }
    const interval = setInterval(() => {
      setNowTickMs(Date.now());
    }, 1000);
    return () => clearInterval(interval);
  }, [isTyping, liveStatus.etaSeconds, liveStatus.updatedAtMs]);
  const [approvingCalendarId, setApprovingCalendarId] = useState<string | null>(null);
  const [calendarProblems, setCalendarProblems] = useState<Record<string, string>>({});
  const [approvedCalendarIds, setApprovedCalendarIds] = useState<Set<string>>(new Set());
  const [approvingMemoryId, setApprovingMemoryId] = useState<string | null>(null);
  const [approvedMemoryIds, setApprovedMemoryIds] = useState<Set<string>>(new Set());
  const [sentCardIds, setSentCardIds] = useState<Set<string>>(new Set());
  const [unconfirmed, setUnconfirmed] = useState<Record<string, string>>({}); // queued, or only in his feed
  const [sendProblems, setSendProblems] = useState<Record<string, string>>({}); // why it was not sent
  const [draftSavedCardIds, setDraftSavedCardIds] = useState<Set<string>>(new Set());
  const [sendErrorCardIds, setSendErrorCardIds] = useState<Set<string>>(new Set());
  const [selectedDraftVariants, setSelectedDraftVariants] = useState<Record<string, number>>({});
  const [replyAllCardOverrides, setReplyAllCardOverrides] = useState<Record<string, boolean>>({});
  const [pendingDraftConfirm, setPendingDraftConfirm] = useState<{
    cardStateKey: string;
    actionId?: string | null;
    caseId?: string | null;
    choiceKey: "d1" | "d2" | "d3" | "ok" | "edit" | "rej";
    body: string;
    channel: string;
    recipient: string;
    recipientsEditable?: boolean;
    subject?: string;
    initialCc?: string[];
    initialBcc?: string[];
    replyAllCc?: string[];
  } | null>(null);

  // Use persistent shared messages from SuperAgentContext
  const messages = superAgent.messages;
  const setMessages = superAgent.setMessages;
  const isWelcomeState =
    messages.length === 0 || (messages.length === 1 && messages[0].id === "initial-msg");

  type DockPhase = "welcome" | "lifting" | "docked";
  interface DockFlight {
    id: number;
    fromX: number;
    fromY: number;
    width: number;
    height: number;
    dx: number;
    dy: number;
    scale: number;
  }
  const [dockPhase, setDockPhase] = useState<DockPhase>(
    isWelcomeState && !isTyping ? "welcome" : "docked"
  );
  const [dockFlight, setDockFlight] = useState<DockFlight | null>(null);
  const [showDockedChar, setShowDockedChar] = useState<boolean>(!(isWelcomeState && !isTyping));
  const panelRef = useRef<HTMLElement>(null);
  const dockSlotRef = useRef<HTMLDivElement>(null);
  const heroCharRef = useRef<HTMLDivElement>(null);
  const lastHeroRectRef = useRef<{ left: number; top: number; width: number; height: number } | null>(null);
  const flyNodeRef = useRef<HTMLDivElement>(null);
  const prevWelcomeRef = useRef<boolean>(isWelcomeState && !isTyping);

  // Cache the hero character's live bounding rect while Welcome Stage is mounted so it is available after unmount
  useEffect(() => {
    const capture = () => {
      const el = heroCharRef.current;
      if (!el) return;
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) {
        lastHeroRectRef.current = { left: r.left, top: r.top, width: r.width, height: r.height };
      }
    };
    capture();
    window.addEventListener("resize", capture);
    return () => window.removeEventListener("resize", capture);
  }, [isWelcomeState, isTyping, isOpen, isFullScreen, agentWidth]);

  useEffect(() => {
    const inWelcome = isWelcomeState && !isTyping;
    if (prevWelcomeRef.current && !inWelcome) {
      prevWelcomeRef.current = false;
      const panelEl = panelRef.current;
      const dockEl = dockSlotRef.current;

      if (panelEl && dockEl) {
        const panelRect = panelEl.getBoundingClientRect();
        const dockRect = dockEl.getBoundingClientRect();
        const heroRect = lastHeroRectRef.current || {
          left: panelRect.left + panelRect.width / 2 - 88,
          top: panelRect.top + panelRect.height * 0.25,
          width: 176,
          height: 168,
        };
        const heroCx = heroRect.left + heroRect.width / 2;
        const heroCy = heroRect.top + heroRect.height / 2;
        const dockCx = dockRect.left + 21;
        const dockCy = dockRect.top + dockRect.height / 2;

        setDockFlight({
          id: Date.now(),
          fromX: heroRect.left - panelRect.left,
          fromY: heroRect.top - panelRect.top,
          width: heroRect.width,
          height: heroRect.height,
          dx: dockCx - heroCx,
          dy: dockCy - heroCy,
          scale: Math.max(0.18, 42 / heroRect.width),
        });
      }

      setDockPhase("lifting");
      setShowDockedChar(false);
      const revealTimer = setTimeout(() => setShowDockedChar(true), 600);
      const timer = setTimeout(() => {
        setDockPhase("docked");
        setDockFlight(null);
      }, 940);
      return () => {
        clearTimeout(revealTimer);
        clearTimeout(timer);
      };
    }
    if (!prevWelcomeRef.current && inWelcome) {
      prevWelcomeRef.current = true;
      setDockPhase("welcome");
      setDockFlight(null);
      setShowDockedChar(false);
    }
  }, [isWelcomeState, isTyping]);

  // Run GPU-composited Web Animations API flight with playful arc + glowing trail
  useEffect(() => {
    const el = flyNodeRef.current;
    if (!dockFlight || !el) return;
    const anim = el.animate(
      [
        {
          transform: "translate3d(0px, 0px, 0) scale(1.06) rotate(0deg)",
          opacity: 1,
          offset: 0,
        },
        {
          transform: `translate3d(${Math.round(dockFlight.dx * 0.38)}px, ${Math.round(dockFlight.dy * 0.48 - 22)}px, 0) scale(0.62) rotate(-7deg)`,
          opacity: 1,
          offset: 0.45,
        },
        {
          transform: `translate3d(${Math.round(dockFlight.dx)}px, ${Math.round(dockFlight.dy)}px, 0) scale(${dockFlight.scale}) rotate(0deg)`,
          opacity: 1,
          offset: 0.88,
        },
        {
          transform: `translate3d(${Math.round(dockFlight.dx)}px, ${Math.round(dockFlight.dy)}px, 0) scale(${dockFlight.scale}) rotate(0deg)`,
          opacity: 0,
          offset: 1,
        },
      ],
      {
        duration: 900,
        easing: "cubic-bezier(0.22, 1, 0.36, 1)",
        fill: "forwards",
      }
    );
    return () => anim.cancel();
  }, [dockFlight]);

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const dockInputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const MAX_INPUT_HEIGHT_PX = 140;
    const syncTextarea = (el: HTMLTextAreaElement | null) => {
      if (!el) return;
      el.style.height = "auto";
      if (el.scrollHeight <= 0) {
        // Element is currently hidden (e.g. inactive responsive breakpoint); leave auto height
        return;
      }
      const clampedHeight = Math.max(22, Math.min(el.scrollHeight, MAX_INPUT_HEIGHT_PX));
      el.style.height = `${clampedHeight}px`;
      el.style.overflowY = el.scrollHeight > MAX_INPUT_HEIGHT_PX ? "auto" : "hidden";
      if (el.scrollHeight > MAX_INPUT_HEIGHT_PX) {
        const caretAtEnd = (el.selectionEnd ?? el.value.length) >= el.value.length - 1;
        if (isListening || caretAtEnd) {
          el.scrollTop = el.scrollHeight;
        }
      }
    };
    syncTextarea(inputRef.current);
    syncTextarea(dockInputRef.current);
  }, [inputQuery, isListening, isOpen]);

  // Keyboard shortcut listener: Ctrl+J to toggle, Esc to close
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        if (isOpen) {
          onClose();
        }
      } else if (e.key === "Escape" && isOpen) {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  // Focus input on open
  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 150);
    }
  }, [isOpen]);

  // Auto-scroll messages
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isTyping]);

  // Dynamic workflow suggestions from the latest real assistant turn only (never leak old turn pills), or context-aware starters
  const lastAssistantMsg = React.useMemo(() => {
    const latest = [...messages]
      .reverse()
      .find((m) => m.sender === "assistant" && m.id !== "initial-msg" && m.id !== "welcome");
    return latest?.suggestedPrompts && latest.suggestedPrompts.length > 0 ? latest : undefined;
  }, [messages]);

  const suggestedChips = React.useMemo(() => {
    if (lastAssistantMsg?.suggestedPrompts && lastAssistantMsg.suggestedPrompts.length > 0) {
      return lastAssistantMsg.suggestedPrompts.slice(0, 3);
    }
    if (currentPageName.toLowerCase().includes("inbox")) {
      return [
        "Summarize unread emails",
        "Explain leak ticket",
        "Draft work order",
        "Which emails urgent",
      ];
    }
    if (currentPageName.toLowerCase().includes("contact")) {
      return [
        "Generate reply for latest email",
        "Summarise unread messages",
        "Draft WhatsApp update",
        "Check lease renewal & rent status",
      ];
    }
    if (currentPageName.toLowerCase().includes("money")) {
      return [
        "Why is the invoice open?",
        "Match open payments",
        "Who is behind on rent?",
      ];
    }
    if (currentPageName.toLowerCase().includes("maintenance")) {
      return [
        "Tickets gone quiet",
        "Electrician status",
        "Quotes over limit",
      ];
    }
    return [
      "What should I do first?",
      "Who is behind on rent?",
      "Show active leases",
    ];
  }, [lastAssistantMsg, currentPageName]);

  const handleSendQuery = async (queryText: string) => {
    const trimmed = queryText.trim();
    if (!trimmed || isTyping) return;
    if (isListening || voiceStageOpen) {
      stopListening();
      setVoiceStageOpen(false);
    }
    setInputQuery("");
    const started = await superAgent.sendQuery(trimmed, `${currentPageName}: ${selectedContext}`);
    if (!started) {
      setInputQuery(queryText);
    }
  };

  const sendQueryRef = useRef(handleSendQuery);
  sendQueryRef.current = handleSendQuery;

  useEffect(() => {
    const onFocus = () => {
      setTimeout(() => inputRef.current?.focus(), 60);
    };
    const onAsk = (e: Event) => {
      const q = (e as CustomEvent<{ query?: string }>)?.detail?.query;
      if (q && q.trim()) {
        void sendQueryRef.current(q);
      } else {
        setTimeout(() => inputRef.current?.focus(), 60);
      }
    };
    window.addEventListener("estateos-focus-astra", onFocus);
    window.addEventListener("estateos-ask-astra", onAsk);
    return () => {
      window.removeEventListener("estateos-focus-astra", onFocus);
      window.removeEventListener("estateos-ask-astra", onAsk);
    };
  }, []);

  const handleApproveCalendar = async (cardId: string, eventId?: string | null, payloadUrl?: string | null) => {
    setApprovingCalendarId(cardId);
    setCalendarProblems((prev) => ({ ...prev, [cardId]: "" }));
    try {
      const url = payloadUrl || `/api/calendar/events/${eventId}/approve`;
      const fullUrl = url.startsWith("http") ? url : `${BACKEND_BASE_URL}${url}`;
      const res = await apiFetch(fullUrl, { method: "POST", headers: { "Content-Type": "application/json" } });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        throw new Error(typeof body?.detail === "string" ? body.detail : `Calendar approval failed (HTTP ${res.status})`);
      }
      setApprovedCalendarIds((prev) => new Set([...prev, cardId]));
    } catch (err) {
      console.error("Failed to approve calendar event:", err);
      const text = err instanceof Error ? err.message : "Could not add this to Google Calendar.";
      setCalendarProblems((prev) => ({ ...prev, [cardId]: text }));
    } finally {
      setApprovingCalendarId(null);
    }
  };

  const handleApproveMemory = async (cardId: string, memoryId?: string | null, payloadUrl?: string | null) => {
    setApprovingMemoryId(cardId);
    try {
      if (memoryId) {
        await approveStandingRule(memoryId);
      } else if (payloadUrl) {
        const fullUrl = payloadUrl.startsWith("http") ? payloadUrl : `${BACKEND_BASE_URL}${payloadUrl}`;
        await apiFetch(fullUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-EstateOS-Client": "dashboard" },
          credentials: "include",
        });
      }
      setApprovedMemoryIds((prev) => new Set([...prev, cardId]));
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("estateos:memory_updated"));
      }
    } catch (err) {
      console.error("Failed to approve memory rule:", err);
    } finally {
      setApprovingMemoryId(null);
    }
  };

  const handleApproveDraft = async (
    cardId: string,
    actionId?: string | null,
    caseId?: string | null,
    customChoice: "d1" | "d2" | "d3" | "ok" | "edit" | "rej" = "d1",
    editedText?: string,
    sendMode?: "send" | "draft",
    recipients?: SendRecipients
  ) => {
    setSendingCardId(cardId);
    setSendErrorCardIds((prev) => {
      const next = new Set(prev);
      next.delete(cardId);
      return next;
    });
    setSendProblems((prev) => {
      if (!(cardId in prev)) return prev;
      const next = { ...prev };
      delete next[cardId];
      return next;
    });
    try {
      const targetId = actionId || caseId;
      if (!targetId) {
        throw new Error("No approval action or ticket ID available for this draft.");
      }
      const cleanId = targetId.startsWith("case-") ? targetId.replace("case-", "") : targetId;
      const res = await approveInboxDraft(cleanId, customChoice, editedText, undefined, undefined, sendMode, recipients);
      const outcome = sendOutcome(res);
      if (outcome.kind === "refused") {
        setSendProblems((prev) => ({ ...prev, [cardId]: outcome.message }));
        throw new Error(outcome.message);
      }
      if (outcome.kind === "draft_saved") {
        setDraftSavedCardIds((prev) => new Set([...prev, cardId]));
      } else if (outcome.kind === "sent") {
        setSentCardIds((prev) => new Set([...prev, cardId]));
      } else {
        setUnconfirmed((prev) => ({ ...prev, [cardId]: outcome.message }));
      }
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("estateos:draft-updated", { detail: { caseId: cleanId } }));
      }
    } catch (err) {
      console.error("Failed to approve draft directly:", err);
      setSendErrorCardIds((prev) => new Set([...prev, cardId]));
    } finally {
      setSendingCardId(null);
    }
  };

  const handleNavigate = (url: string) => {
    // Disambiguate /messages -> /inbox so code never breaks
    let target = url;
    if (target === "/messages" || target.startsWith("/messages?")) {
      target = target.replace("/messages", "/inbox");
    }
    // Only yield/close if in center modal mode OR if navigating to an item that opens a right drawer
    const opensDrawer = target.includes("ticket=") || target.includes("invoice=") || target.includes("tx=") || target.includes("thread=");
    if (panelMode === "center" || opensDrawer) {
      onClose();
    }
    // Perform client-side Next.js navigation without hard-reloading the browser or wiping state
    router.push(target);
    // Dispatch instant sync event for same-page transitions
    if (typeof window !== "undefined") {
      window.dispatchEvent(new CustomEvent("estateos:navigate", { detail: { url: target } }));
    }
  };

  const handleActionClick = (action: AssistantAction) => {
    if (action.actionType === "approve_memory" && typeof action.payload === "string") {
      const match = action.payload.match(/memory\/([^/]+)\/approve/);
      const memId = match ? match[1] : undefined;
      handleApproveMemory(action.payload, memId, action.payload);
      return;
    }
    if (action.actionType === "approve_calendar" && typeof action.payload === "string") {
      const match = action.payload.match(/events\/([^/]+)\/approve/);
      const eventId = match ? match[1] : undefined;
      handleApproveCalendar(action.payload, eventId, action.payload);
      return;
    }
    if (action.actionType === "external_link" && typeof action.payload === "string") {
      window.open(action.payload, "_blank", "noopener,noreferrer");
      return;
    }
    if (action.actionType === "query" && typeof action.payload === "string") {
      handleSendQuery(action.payload);
      return;
    }
    if (action.actionType === "navigate" && typeof action.payload === "string") {
      handleNavigate(action.payload);
      return;
    }
    if (onActionTriggered) {
      onActionTriggered(action.actionType, action.payload);
    } else {
      superAgent.triggerPageAction(action.actionType, action.payload);
    }
  };





  // Real conversations list for mobile drawer (no synthetic fallback items)
  const displayConversations = React.useMemo(() => {
    if (superAgent.conversations && superAgent.conversations.length > 0) {
      return superAgent.conversations.map((c) => ({
        id: c.id,
        title: c.title || "Untitled Chat",
        date: c.last_turn_at
          ? formatShortDate(new Date(c.last_turn_at))
          : "Today",
      }));
    }
    return [];
  }, [superAgent.conversations]);

  const getDataTableBadgeClass = (color: string | undefined, cardDark: boolean) => {
    const c = (color || "blue").toLowerCase();
    if (c === "rose" || c === "red") {
      return cardDark
        ? "bg-rose-950/60 text-rose-300 border-rose-800/50"
        : "bg-rose-50 text-rose-700 border-rose-200";
    }
    if (c === "emerald") {
      return cardDark
        ? "bg-emerald-950/60 text-emerald-300 border-emerald-800/50"
        : "bg-emerald-50 text-emerald-700 border-emerald-200";
    }
    if (c === "amber" || c === "orange") {
      return cardDark
        ? "bg-amber-950/60 text-amber-300 border-amber-800/50"
        : "bg-amber-50 text-amber-800 border-amber-200";
    }
    return cardDark
      ? "bg-blue-950/60 text-blue-300 border-blue-800/50"
      : "bg-blue-50 text-blue-700 border-blue-200";
  };

  const renderTableCellValue = (colName: string, rawVal: unknown, cardDark: boolean) => {
    const strVal = rawVal === null || rawVal === undefined || String(rawVal).trim() === "" ? "—" : String(rawVal);
    if (/^#[0-9a-f]{6,8}$/i.test(strVal)) {
      return (
        <span
          className={cn(
            "font-mono text-[10.5px] font-semibold px-1.5 py-0.5 rounded border inline-block whitespace-nowrap",
            cardDark ? "bg-sky-500/15 text-sky-300 border-sky-500/30" : "bg-sky-50 text-sky-800 border-sky-200"
          )}
        >
          {strVal}
        </span>
      );
    }

    const colLow = colName.toLowerCase();
    const valLow = strVal.toLowerCase();
    if (colLow === "urgency" || colLow === "priority" || colLow === "status" || colLow === "state" || colLow === "verdict") {
      let tone = cardDark
        ? "bg-[#1A1F26] border-[#262F3A] text-[#CBD5E1]"
        : "bg-[#F3F4F6] border-[#E5E7EB] text-[#374151]";
      if (["emergency", "urgent", "overcharge", "overdue"].includes(valLow)) {
        tone = cardDark
          ? "bg-rose-950/60 border-rose-800/50 text-rose-300"
          : "bg-rose-50 border-rose-200 text-rose-700";
      } else if (["high", "p1", "waiting on owner", "waiting on third party", "proposed"].includes(valLow)) {
        tone = cardDark
          ? "bg-amber-950/60 border-amber-800/50 text-amber-300"
          : "bg-amber-50 border-amber-200 text-amber-800";
      } else if (["active", "fair", "confirmed", "resolved", "open"].includes(valLow)) {
        tone = cardDark
          ? "bg-emerald-950/50 border-emerald-800/40 text-emerald-300"
          : "bg-emerald-50 border-emerald-200 text-emerald-700";
      }
      return (
        <span className={cn("text-[10.5px] font-medium px-1.5 py-0.5 rounded border inline-block whitespace-nowrap capitalize", tone)}>
          {strVal}
        </span>
      );
    }

    if (colLow === "summary") {
      return (
        <span className={cn("block min-w-[160px] max-w-[240px] whitespace-normal leading-snug line-clamp-2", cardDark ? "text-[#CBD5E1]" : "text-[#374151]")}>
          {strVal}
        </span>
      );
    }

    return (
      <span
        className={cn(
          "whitespace-nowrap",
          colLow === "tenant" || colLow === "property" || colLow === "name" || colLow === "contractor"
            ? cardDark
              ? "font-medium text-[#F3F4F6]"
              : "font-medium text-[#0A0A0A]"
            : cardDark
              ? "text-[#CBD5E1]"
              : "text-[#374151]"
        )}
      >
        {strVal}
      </span>
    );
  };

  const renderPreviewCardsBlock = (msg: AssistantMessage, cardDark: boolean, isMobileGlass: boolean = false) => {
    const cardsToRender: PreviewCardData[] =
      msg.previewCards && msg.previewCards.length > 0
        ? msg.previewCards
        : msg.previewCard
          ? [msg.previewCard]
          : [];
    if (cardsToRender.length === 0) return null;

    const surfaceCls = isMobileGlass
      ? "bg-[#091526]/85 border-white/12 backdrop-blur-xl rounded-[14px]"
      : cardDark
        ? "bg-[#13171C] border-[#222830] rounded-[14px]"
        : "bg-[#F8FAFC] border-[#E5E7EB] rounded-[14px]";

    const innerBoxCls = isMobileGlass
      ? "border-l border-cyan-400/40 pl-3 py-0.5"
      : cardDark
        ? "border-l border-[#2B3440] pl-3.5 py-0.5"
        : "border-l border-[#CBD5E1] pl-3.5 py-0.5";

    return (
      <div className="space-y-2.5 mt-2 w-full min-w-0">
        {cardsToRender.map((pCard: PreviewCardData, cardIdx: number) => {
          const cardStateKey = pCard.actionId || `${msg.id}-${cardIdx}`;

          return (
            <div
              key={pCard.actionId || pCard.caseId || `${msg.id}-preview-${cardIdx}`}
              className={cn(
                "border p-3.5 space-y-2.5 animate-in fade-in-50 duration-150 min-w-0 max-w-full overflow-hidden transition-colors",
                surfaceCls
              )}
            >
              {pCard.type === "draft_message" && pCard.personaName && (
                <div
                  className={cn("flex items-center gap-1.5 text-[10.5px] font-medium", cardDark ? "text-[#94A3B8]" : "text-[#6B7280]")}
                  title={`Drafted using the persona file "${pCard.personaName}" (version ${pCard.personaVersion ?? 1})`}
                >
                  <UserCheck className="w-3.5 h-3.5 text-[#1a73e8] shrink-0" />
                  <span>Acting as Harjot</span>
                  <span className="font-normal opacity-80 truncate">· {pCard.personaName} v{pCard.personaVersion ?? 1}</span>
                </div>
              )}

              {pCard.type === "data_table" ? (
                (() => {
                  const cols = pCard.columns || [];
                  const tableRows = pCard.rows || [];
                  const targetUrl = pCard.targetUrl || "/";
                  const footerLabel =
                    targetUrl === "/tenants"
                      ? "Open Tenants"
                      : targetUrl === "/maintenance"
                        ? "Open Maintenance"
                        : targetUrl === "/calendar"
                          ? "Open Calendar"
                          : targetUrl === "/money"
                            ? "Open in Money"
                            : targetUrl === "/contacts"
                              ? "Open Contacts"
                              : targetUrl === "/"
                                ? "Open Dashboard"
                                : "View Details";

                  return (
                    <div className="space-y-2.5 min-w-0">
                      <div className="flex items-center justify-between text-[11.5px] gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="w-1.5 h-1.5 rounded-full bg-[#1a73e8] shrink-0" />
                          <span className={cn("font-semibold text-[13px] truncate", cardDark ? "text-[#F3F4F6]" : "text-[#0F172A]")}>
                            {pCard.title || "Portfolio Records"}
                          </span>
                        </div>
                        {pCard.unitLabel && (
                          <span
                            className={cn(
                              "text-[11px] shrink-0",
                              cardDark ? "text-[#94A3B8]" : "text-[#64748B]"
                            )}
                          >
                            {pCard.unitLabel}
                          </span>
                        )}
                      </div>

                      {pCard.subtitle && (
                        <div className={cn("text-[11px]", cardDark ? "text-[#94A3B8]" : "text-[#6B7280]")}>
                          {pCard.subtitle}
                        </div>
                      )}

                      {cols.length > 0 && tableRows.length > 0 && (
                        isFullScreen ? (
                          <div className={cn("rounded-[8px] border overflow-x-auto max-w-full", innerBoxCls)}>
                            <table className="w-full text-left border-collapse text-[11.5px]">
                              <thead>
                                <tr className={cn("border-b", cardDark ? "border-[#1E2328] bg-[#11161C]/80" : "border-[#E8E8E5] bg-[#F8FAFC]")}>
                                  {cols.map((colName) => (
                                    <th
                                      key={colName}
                                      className={cn(
                                        "px-2.5 py-2 text-[10px] font-mono uppercase tracking-wider font-semibold whitespace-nowrap",
                                        cardDark ? "text-[#94A3B8]" : "text-[#6B7280]"
                                      )}
                                    >
                                      {colName}
                                    </th>
                                  ))}
                                </tr>
                              </thead>
                              <tbody className={cn("divide-y", cardDark ? "divide-[#1E2328]" : "divide-[#F0F0EE]")}>
                                {tableRows.map((rowObj, rIdx) => (
                                  <tr
                                    key={rIdx}
                                    className={cn(
                                      "transition-colors",
                                      cardDark ? "hover:bg-[#192028]/70" : "hover:bg-[#F9FAFB]"
                                    )}
                                  >
                                    {cols.map((colName) => (
                                      <td key={colName} className="px-2.5 py-2 align-top">
                                        {renderTableCellValue(colName, rowObj?.[colName], cardDark)}
                                      </td>
                                    ))}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        ) : (
                          <div className={cn("divide-y", cardDark ? "divide-[#1E242C]" : "divide-[#E5E7EB]")}>
                            {tableRows.map((rowObj, rIdx) => {
                              const statusKey = cols.find((c) =>
                                ["urgency", "priority", "status", "state", "verdict"].includes(c.toLowerCase())
                              );
                              const idKey = cols.find((c) =>
                                ["ticket", "id", "ref", "code", "reference"].includes(c.toLowerCase()) ||
                                /^#[0-9a-f]{5,8}$/i.test(String(rowObj?.[c] ?? ""))
                              );
                              const titleKey =
                                cols.find((c) =>
                                  ["tenant", "name", "contractor", "subject", "title", "person"].includes(c.toLowerCase())
                                ) || cols.find((c) => c !== statusKey && c !== idKey);
                              const detailCols = cols.filter(
                                (c) => c !== statusKey && c !== idKey && c !== titleKey
                              );
                              const statusRaw = statusKey ? String(rowObj?.[statusKey] ?? "").trim() : "";
                              const statusLow = statusRaw.toLowerCase();
                              const statusDotColor =
                                ["emergency", "urgent", "overcharge", "overdue"].includes(statusLow)
                                  ? "bg-red-500"
                                  : ["high", "p1", "waiting on owner", "waiting on third party", "proposed"].includes(statusLow)
                                    ? "bg-amber-500"
                                    : ["active", "fair", "confirmed", "resolved", "open"].includes(statusLow)
                                      ? "bg-emerald-500"
                                      : "bg-blue-500";

                              return (
                                <div
                                  key={rIdx}
                                  className="py-2.5 first:pt-1 last:pb-1 space-y-1"
                                >
                                  <div className="flex items-start justify-between gap-2 min-w-0">
                                    <div className="flex items-baseline gap-2 flex-wrap min-w-0">
                                      {idKey && rowObj?.[idKey] && (
                                        <span
                                          className={cn(
                                            "font-mono text-[11px] font-medium shrink-0",
                                            cardDark ? "text-sky-400" : "text-[#1a73e8]"
                                          )}
                                        >
                                          {String(rowObj[idKey])}
                                        </span>
                                      )}
                                      {titleKey && rowObj?.[titleKey] && (
                                        <span
                                          className={cn(
                                            "text-[13px] font-semibold leading-snug break-words",
                                            cardDark ? "text-[#F3F4F6]" : "text-[#0F172A]"
                                          )}
                                        >
                                          {String(rowObj[titleKey])}
                                        </span>
                                      )}
                                    </div>
                                    {statusRaw && (
                                      <span
                                        className={cn(
                                          "inline-flex items-center gap-1.5 text-[11px] font-medium shrink-0 capitalize whitespace-nowrap",
                                          cardDark ? "text-[#CBD5E1]" : "text-[#475569]"
                                        )}
                                      >
                                        <span className={cn("w-1.5 h-1.5 rounded-full shrink-0", statusDotColor)} />
                                        {statusRaw}
                                      </span>
                                    )}
                                  </div>

                                  {detailCols.length > 0 && (
                                    <div className="flex flex-wrap gap-x-4 gap-y-0.5">
                                      {detailCols.map((colName) => {
                                        const val = rowObj?.[colName];
                                        if (val === null || val === undefined || String(val).trim() === "") return null;
                                        return (
                                          <div
                                            key={colName}
                                            className={cn(
                                              "text-[12px] leading-snug break-words",
                                              cardDark ? "text-[#94A3B8]" : "text-[#475569]"
                                            )}
                                          >
                                            <span className={cn("text-[11px] mr-1", cardDark ? "text-[#64748B]" : "text-[#64748B]")}>
                                              {colName}:
                                            </span>
                                            <span>{String(val)}</span>
                                          </div>
                                        );
                                      })}
                                    </div>
                                  )}
                                </div>
                              );
                            })}
                          </div>
                        )
                      )}

                      <div className={cn("pt-1 flex items-center justify-end border-t", cardDark ? "border-[#1E2328]/60" : "border-[#E8E8E5]")}>
                        <button
                          type="button"
                          onClick={() => handleNavigate(targetUrl)}
                          className={cn(
                            "text-[11px] font-medium flex items-center gap-1 cursor-pointer transition-colors",
                            isMobileGlass ? "text-cyan-400 hover:text-cyan-300" : "text-[#1a73e8] hover:text-[#1557b0]"
                          )}
                        >
                          <span>{footerLabel}</span>
                          <ExternalLink className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  );
                })()
              ) : pCard.type === "tenant_lease" ? (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between text-[11.5px] gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" />
                      <span className={cn("font-semibold text-[13px] truncate", cardDark ? "text-[#F3F4F6]" : "text-[#0F172A]")}>
                        {pCard.title || pCard.recipient || "Tenant"}
                      </span>
                    </div>
                    {pCard.status && (
                      <span
                        className={cn(
                          "text-[11px] font-medium capitalize shrink-0",
                          cardDark ? "text-emerald-400" : "text-emerald-700"
                        )}
                      >
                        {pCard.status}
                      </span>
                    )}
                  </div>

                  {(pCard.unitLabel || pCard.subtitle) && (
                    <div className={cn("text-[12.5px] font-medium", cardDark ? "text-[#E2E8F0]" : "text-[#1F2937]")}>
                      {pCard.unitLabel || pCard.subtitle}
                    </div>
                  )}

                  {(pCard.leaseStart || pCard.leaseEnd) && (
                    <div className={cn("flex items-center gap-2 text-[12px]", innerBoxCls, cardDark ? "text-[#CBD5E1]" : "text-[#374151]")}>
                      <Calendar className={cn("w-3.5 h-3.5 shrink-0", isMobileGlass ? "text-cyan-400" : "text-[#1a73e8]")} />
                      <span>
                        {pCard.leaseStart && pCard.leaseEnd
                          ? `${pCard.leaseStart} to ${pCard.leaseEnd}`
                          : pCard.leaseStart
                            ? `From ${pCard.leaseStart}`
                            : `Until ${pCard.leaseEnd}`}
                      </span>
                    </div>
                  )}

                  {pCard.body && (
                    <div className={cn("text-[12px] leading-relaxed", cardDark ? "text-[#94A3B8]" : "text-[#4B5563]")}>
                      {cleanCardBody(pCard.body)}
                    </div>
                  )}

                  <div className={cn("pt-1 flex items-center justify-end border-t", cardDark ? "border-[#1E2328]/60" : "border-[#E8E8E5]")}>
                    <button
                      type="button"
                      onClick={() => handleNavigate(pCard.targetUrl || "/tenants")}
                      className={cn(
                        "text-[11px] font-medium flex items-center gap-1 cursor-pointer transition-colors",
                        isMobileGlass ? "text-cyan-400 hover:text-cyan-300" : "text-[#1a73e8] hover:text-[#1557b0]"
                      )}
                    >
                      <span>Open Tenants</span>
                      <ExternalLink className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              ) : pCard.type === "case_summary" ? (
                (() => {
                  const cleanBody = cleanCardBody(pCard.body || pCard.title);
                  const contractor = resolveContractorName(pCard);
                  const isUrgent = pCard.badgeLabel === "URGENT" || pCard.badgeColor === "rose" || /emergency|urgent/i.test(pCard.title || "");
                  const poCap = pCard.amount || (cleanBody.match(/€\s*\d+(?:[.,]\d+)*(?:,-)?/)?.[0] ? `${cleanBody.match(/€\s*\d+(?:[.,]\d+)*(?:,-)?/)?.[0]} PO Cap` : null);

                  return (
                    <div className="space-y-2.5">
                      <div className="flex items-center justify-between text-[11.5px] gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span
                            className={cn(
                              "w-1.5 h-1.5 rounded-full shrink-0",
                              isUrgent ? "bg-rose-500" : "bg-[#1a73e8]"
                            )}
                          />
                          <span
                            className={cn(
                              "text-[11px] font-semibold uppercase tracking-wide shrink-0",
                              isUrgent
                                ? cardDark
                                  ? "text-rose-400"
                                  : "text-rose-700"
                                : cardDark
                                  ? "text-sky-400"
                                  : "text-[#1a73e8]"
                            )}
                          >
                            {isUrgent ? "Urgent" : "Ticket"}
                          </span>
                          {pCard.unitLabel && (
                            <span className={cn("font-semibold text-[13px] truncate", cardDark ? "text-[#F3F4F6]" : "text-[#0F172A]")}>
                              · {pCard.unitLabel}
                            </span>
                          )}
                        </div>
                        {pCard.status && (
                          <span
                            className={cn(
                              "text-[11px] capitalize shrink-0",
                              cardDark ? "text-[#94A3B8]" : "text-[#64748B]"
                            )}
                          >
                            {pCard.status}
                          </span>
                        )}
                      </div>
                      <div className={cn("text-[12.5px] leading-relaxed font-sans break-words [overflow-wrap:anywhere]", cardDark ? "text-[#E2E8F0]" : "text-[#1F2937]")}>
                        {cleanBody}
                      </div>
                      {(contractor || poCap) && (
                        <div className={cn("flex flex-wrap items-center justify-between gap-2 pt-2 border-t text-[11px]", cardDark ? "border-[#1E2328]" : "border-[#E8E8E5]")}>
                          {contractor ? (
                            <div className={cn("flex items-center gap-1.5", cardDark ? "text-[#94A3B8]" : "text-[#6B7280]")}>
                              <Wrench className={cn("w-3.5 h-3.5 shrink-0", cardDark ? "text-[#64748B]" : "text-[#9CA3AF]")} />
                              <span>
                                Contractor: <strong className={cn("font-medium", cardDark ? "text-[#E2E8F0]" : "text-[#0A0A0A]")}>{contractor}</strong>
                              </span>
                            </div>
                          ) : (
                            <span />
                          )}
                          {poCap && (
                            <span
                              className={cn(
                                "font-mono text-[10.5px] font-semibold px-2 py-0.5 rounded border",
                                cardDark ? "text-amber-300 bg-amber-950/40 border-amber-800/40" : "text-amber-800 bg-amber-50 border-amber-200"
                              )}
                            >
                              {poCap}
                            </span>
                          )}
                        </div>
                      )}
                      <div className={cn("pt-1 flex items-center justify-end border-t", cardDark ? "border-[#1E2328]/60" : "border-[#E8E8E5]")}>
                        <button
                          type="button"
                          onClick={() => {
                            if (pCard?.targetUrl?.startsWith("http")) {
                              window.open(pCard.targetUrl, "_blank", "noopener,noreferrer");
                            } else {
                              handleNavigate(pCard?.targetUrl || (pCard?.caseId ? `/maintenance?ticket=${pCard.caseId}` : "/maintenance"));
                            }
                          }}
                          className={cn(
                            "text-[11px] font-medium flex items-center gap-1 cursor-pointer transition-colors",
                            isMobileGlass ? "text-cyan-400 hover:text-cyan-300" : "text-[#1a73e8] hover:text-[#1557b0]"
                          )}
                        >
                          <span>
                            {pCard?.targetUrl?.startsWith("/inbox") ? "Open in Messages" : "Open in Maintenance"}
                          </span>
                          <ExternalLink className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  );
                })()
              ) : pCard.type === "financial_item" ? (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[11px]">
                    <span
                      className={cn(
                        "font-mono text-[10px] uppercase px-1.5 py-0.5 rounded border",
                        cardDark ? "bg-[#1F252C] text-[#CBD5E1] border-[#29323B]" : "bg-[#FFFFFF] text-[#4B5563] border-[#E8E8E5]"
                      )}
                    >
                      {pCard.badgeLabel || "FINANCE"}
                    </span>
                    {pCard.amount && (
                      <span className={cn("font-mono text-[14px] font-bold", cardDark ? "text-rose-400" : "text-rose-600")}>
                        {pCard.amount}
                      </span>
                    )}
                  </div>
                  <div className={cn("text-[13px] font-semibold break-words", cardDark ? "text-[#F9FAFB]" : "text-[#0A0A0A]")}>
                    {pCard.title}
                  </div>
                  <div className={cn("text-[12px] leading-relaxed break-words [overflow-wrap:anywhere]", cardDark ? "text-[#94A3B8]" : "text-[#4B5563]")}>
                    {cleanCardBody(pCard.subtitle || pCard.body)}
                  </div>
                  <div className={cn("pt-2 flex items-center justify-between border-t text-[11px]", cardDark ? "border-[#1E2328]" : "border-[#E8E8E5]")}>
                    <span className={cn("font-mono text-[10.5px]", cardDark ? "text-[#64748B]" : "text-[#888888]")}>
                      {pCard.dueDate ? `Date: ${pCard.dueDate}` : pCard.unitLabel}
                    </span>
                    <button
                      type="button"
                      onClick={() => handleNavigate(pCard?.targetUrl || "/money")}
                      className={cn(
                        "font-medium flex items-center gap-1 cursor-pointer transition-colors",
                        isMobileGlass ? "text-cyan-400 hover:text-cyan-300" : "text-[#1a73e8] hover:text-[#1557b0]"
                      )}
                    >
                      <span>Open in Money</span>
                      <ExternalLink className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              ) : pCard.type === "calendar_item" ? (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between text-[11px]">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={cn(
                          "font-mono text-[10px] uppercase px-1.5 py-0.5 rounded border flex items-center gap-1 shrink-0",
                          cardDark ? "bg-[#1F252C] text-[#CBD5E1] border-[#29323B]" : "bg-[#FFFFFF] text-[#4B5563] border-[#E8E8E5]"
                        )}
                      >
                        <Calendar className="w-3 h-3 text-[#1a73e8]" />
                        {pCard.badgeLabel || "GOOGLE CALENDAR"}
                      </span>
                      {pCard.unitLabel && (
                        <span className={cn("font-medium truncate max-w-[200px]", cardDark ? "text-[#F3F4F6]" : "text-[#0A0A0A]")}>
                          {pCard.unitLabel}
                        </span>
                      )}
                    </div>
                    <span
                      className={cn(
                        "text-[10.5px] font-mono capitalize shrink-0",
                        approvedCalendarIds.has(cardStateKey) || pCard.status === "confirmed"
                          ? cardDark
                            ? "text-emerald-400 font-semibold"
                            : "text-emerald-700 font-semibold"
                          : cardDark
                            ? "text-amber-400"
                            : "text-amber-700"
                      )}
                    >
                      {approvedCalendarIds.has(cardStateKey) || pCard.status === "confirmed" ? "Confirmed" : "Proposed"}
                    </span>
                  </div>
                  <div className={cn("text-[13px] font-semibold", cardDark ? "text-[#F9FAFB]" : "text-[#0A0A0A]")}>
                    {pCard.title}
                  </div>
                  <div className={cn("space-y-1.5 text-[12px]", innerBoxCls, cardDark ? "text-[#CBD5E1]" : "text-[#374151]")}>
                    <div className={cn("flex items-center gap-1.5", cardDark ? "text-[#E2E8F0]" : "text-[#111827]")}>
                      <Clock className="w-3.5 h-3.5 text-[#1a73e8]" />
                      <span className="font-medium">{pCard.dueDate || pCard.subtitle}</span>
                    </div>
                    {pCard.contractor && (
                      <div className={cn("text-[11.5px]", cardDark ? "text-[#94A3B8]" : "text-[#4B5563]")}>
                        Contractor: <span className={cardDark ? "text-[#F1F5F9]" : "text-[#0A0A0A]"}>{pCard.contractor}</span>
                      </div>
                    )}
                    {pCard.body && (
                      <div className={cn("text-[11.5px] whitespace-pre-line border-t pt-1 mt-1", cardDark ? "text-[#94A3B8] border-[#1E2328]" : "text-[#4B5563] border-[#E8E8E5]")}>
                        {pCard.body}
                      </div>
                    )}
                  </div>
                  {calendarProblems[cardStateKey] && (
                    <p role="alert" className={cn("text-[11.5px]", cardDark ? "text-red-400" : "text-red-700")}>
                      {calendarProblems[cardStateKey]}
                    </p>
                  )}
                  <div className={cn("pt-1.5 flex items-center justify-between border-t", cardDark ? "border-[#1E2328]" : "border-[#E8E8E5]")}>
                    <span className={cn("text-[10.5px] font-mono", cardDark ? "text-[#64748B]" : "text-[#6B7280]")}>
                      {approvedCalendarIds.has(cardStateKey) || pCard.status === "confirmed"
                        ? "Synced to Google Calendar"
                        : "Requires 1-click confirmation"}
                    </span>
                    {approvedCalendarIds.has(cardStateKey) || pCard.status === "confirmed" ? (
                      <div className={cn("flex items-center gap-1.5 text-[11.5px] font-semibold", cardDark ? "text-emerald-400" : "text-emerald-700")}>
                        <CheckCircle2 className="w-4 h-4" />
                        <span>Added to Google Calendar</span>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handleApproveCalendar(cardStateKey, pCard?.actionId)}
                        disabled={approvingCalendarId === cardStateKey}
                        className="px-3 py-1.5 rounded-[7px] bg-[#1a73e8] hover:bg-[#1557b0] text-[#FFFFFF] font-semibold text-[11.5px] flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                      >
                        {approvingCalendarId === cardStateKey ? (
                          <>
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            <span>Syncing...</span>
                          </>
                        ) : (
                          <>
                            <Check className="w-3.5 h-3.5" />
                            <span>Approve & Add to Calendar</span>
                          </>
                        )}
                      </button>
                    )}
                  </div>
                </div>
              ) : pCard.type === "document_item" ? (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[11px]">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={cn(
                          "font-mono text-[10px] uppercase px-1.5 py-0.5 rounded border flex items-center gap-1 shrink-0",
                          cardDark ? "bg-[#1F252C] text-[#CBD5E1] border-[#29323B]" : "bg-[#FFFFFF] text-[#4B5563] border-[#E8E8E5]"
                        )}
                      >
                        <FileText className="w-3 h-3 text-[#1a73e8]" />
                        {pCard.badgeLabel || "GOOGLE DRIVE"}
                      </span>
                      {pCard.unitLabel && (
                        <span className={cn("font-medium truncate max-w-[200px]", cardDark ? "text-[#F3F4F6]" : "text-[#0A0A0A]")}>
                          {pCard.unitLabel}
                        </span>
                      )}
                    </div>
                    {pCard.status && (
                      <span className={cn("text-[10.5px] font-mono shrink-0", cardDark ? "text-emerald-400" : "text-emerald-700")}>
                        {pCard.status}
                      </span>
                    )}
                  </div>
                  <div className={cn("text-[13px] font-semibold", cardDark ? "text-[#F9FAFB]" : "text-[#0A0A0A]")}>
                    {pCard.title}
                  </div>
                  {pCard.body && (
                    <div className={cn("text-[12.5px] font-sans leading-relaxed break-words [overflow-wrap:anywhere]", innerBoxCls, cardDark ? "text-[#CBD5E1]" : "text-[#374151]")}>
                      {pCard.body}
                    </div>
                  )}
                  <div className="pt-1.5 flex items-center justify-end">
                    <button
                      type="button"
                      onClick={() => {
                        if (pCard?.targetUrl?.startsWith("http")) {
                          window.open(pCard.targetUrl, "_blank", "noopener,noreferrer");
                        } else {
                          handleNavigate(pCard?.targetUrl || "/documents");
                        }
                      }}
                      className={cn(
                        "text-[11px] font-medium flex items-center gap-1 cursor-pointer transition-colors",
                        isMobileGlass ? "text-cyan-400 hover:text-cyan-300" : "text-[#1a73e8] hover:text-[#1557b0]"
                      )}
                    >
                      <span>Open in Google Drive</span>
                      <ExternalLink className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              ) : pCard.type === "memory_item" ? (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[11px]">
                    <div className="flex items-center gap-2 min-w-0">
                      <span
                        className={cn(
                          "font-mono text-[10px] uppercase px-1.5 py-0.5 rounded border flex items-center gap-1 shrink-0",
                          cardDark ? "bg-[#1F252C] text-[#CBD5E1] border-[#29323B]" : "bg-[#FFFFFF] text-[#4B5563] border-[#E8E8E5]"
                        )}
                      >
                        <Sparkles className="w-3 h-3 text-[#1a73e8]" />
                        {pCard.badgeLabel || "POLICY PROPOSAL"}
                      </span>
                      {pCard.unitLabel && (
                        <span className={cn("font-medium truncate max-w-[200px]", cardDark ? "text-[#F3F4F6]" : "text-[#0A0A0A]")}>
                          {pCard.unitLabel}
                        </span>
                      )}
                    </div>
                    <span
                      className={cn(
                        "text-[10.5px] font-mono shrink-0",
                        approvedMemoryIds.has(pCard.actionId || "")
                          ? cardDark
                            ? "text-emerald-400"
                            : "text-emerald-700"
                          : cardDark
                            ? "text-amber-400"
                            : "text-amber-700"
                      )}
                    >
                      {approvedMemoryIds.has(pCard.actionId || "") ? "Active Rule" : "Pending Activation"}
                    </span>
                  </div>
                  <div className={cn("text-[13px] font-semibold", cardDark ? "text-[#F9FAFB]" : "text-[#0A0A0A]")}>
                    {pCard.title || "Proposed Standing Rule"}
                  </div>
                  {pCard.body && (
                    <div className={cn("text-[12.5px] font-sans leading-relaxed break-words [overflow-wrap:anywhere]", innerBoxCls, cardDark ? "text-[#CBD5E1]" : "text-[#374151]")}>
                      {pCard.body}
                    </div>
                  )}
                  <div className={cn("pt-1.5 flex items-center justify-between border-t", cardDark ? "border-[#1E2328]" : "border-[#E8E8E5]")}>
                    <span className={cn("text-[10.5px] font-mono", cardDark ? "text-[#64748B]" : "text-[#6B7280]")}>
                      {approvedMemoryIds.has(pCard.actionId || "") ? "Enforced across all workflows" : "Requires owner sign-off"}
                    </span>
                    {approvedMemoryIds.has(pCard.actionId || "") ? (
                      <div className={cn("flex items-center gap-1.5 text-[11.5px] font-semibold", cardDark ? "text-emerald-400" : "text-emerald-700")}>
                        <CheckCircle2 className="w-4 h-4" />
                        <span>Rule Activated</span>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handleApproveMemory(pCard?.actionId || cardStateKey, pCard?.actionId)}
                        disabled={approvingMemoryId === (pCard?.actionId || cardStateKey)}
                        className="px-3 py-1.5 rounded-[7px] bg-[#1a73e8] hover:bg-[#1557b0] text-[#FFFFFF] font-semibold text-[11.5px] flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-50"
                      >
                        {approvingMemoryId === (pCard?.actionId || cardStateKey) ? (
                          <>
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            <span>Activating...</span>
                          </>
                        ) : (
                          <>
                            <Check className="w-3.5 h-3.5" />
                            <span>Activate Standing Rule</span>
                          </>
                        )}
                      </button>
                    )}
                  </div>
                </div>
              ) : pCard.type === "notice" ? (
                <div className="space-y-2.5 min-w-0">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11.5px] min-w-0">
                    <span
                      className={cn(
                        "inline-flex items-center gap-1.5 font-semibold shrink-0",
                        cardDark ? "text-amber-400" : "text-amber-700"
                      )}
                    >
                      <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
                      {t(pCard.badgeLabel || "Notice")}
                    </span>
                    <span className={cn("text-[11px] truncate min-w-0 max-w-full", cardDark ? "text-[#64748B]" : "text-[#64748B]")}>
                      {pCard.unitLabel || "Action Required"}
                    </span>
                  </div>

                  <div className={cn("text-[13px] font-semibold", cardDark ? "text-[#F9FAFB]" : "text-[#0F172A]")}>
                    {t(pCard.title || "Action Notice")}
                  </div>

                  <div
                    className={cn(
                      "text-[12.5px] leading-relaxed font-sans break-words [overflow-wrap:anywhere]",
                      innerBoxCls,
                      cardDark ? "text-[#E2E8F0]" : "text-[#334155]"
                    )}
                  >
                    {t(pCard.body || "")}
                  </div>

                  <div className={cn("pt-1.5 flex flex-wrap items-center justify-between gap-2 border-t", cardDark ? "border-[#1E2328]" : "border-[#E8E8E5]")}>
                    <span className={cn("text-[10.5px] font-mono shrink-0", cardDark ? "text-[#64748B]" : "text-[#888888]")}>
                      {t("Status")}: {t(pCard.status || "pending")}
                    </span>
                    <div className="flex flex-wrap items-center gap-2">
                      {pCard.caseId && (
                        <button
                          type="button"
                          disabled={isTyping}
                          onClick={() => handleSendQuery(`draft a reply for case ${pCard?.caseId}`)}
                          className={cn(
                            "px-2.5 py-1 rounded-[6px] border text-[11px] font-medium transition-colors cursor-pointer whitespace-nowrap disabled:opacity-50 disabled:cursor-not-allowed",
                            cardDark
                              ? "bg-[#181818] hover:bg-[#222222] border-[#262626] text-[#FFFFFF]"
                              : "bg-[#0A0A0A] hover:bg-[#222222] border-[#0A0A0A] text-[#FFFFFF]"
                          )}
                        >
                          {t("Retry Draft")}
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleNavigate(pCard?.targetUrl || (pCard?.caseId ? `/inbox?thread=case-${pCard.caseId}` : "/inbox"))}
                        className="text-[11px] text-[#1a73e8] hover:underline flex items-center gap-1 cursor-pointer font-medium whitespace-nowrap"
                      >
                        <span>{t("Open in Inbox")}</span>
                        <ExternalLink className="w-3 h-3 shrink-0" />
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                (() => {
                  const rawVariants =
                    pCard.variants && pCard.variants.length > 0 ? pCard.variants : pCard.body ? [pCard.body] : [];
                  const variantIndex = selectedDraftVariants[cardStateKey] ?? 0;
                  const draftEditKey = `${cardStateKey}:${variantIndex}`;
                  const baseDraftBody = rawVariants[variantIndex] || pCard.body || "";
                  const activeDraftBody = editingDraftBodies[draftEditKey] ?? baseDraftBody;
                  const isEditingThisDraft = editingDraftCards.has(cardStateKey);
                  const isDraftPending =
                    (!pCard.status || pCard.status === "pending") &&
                    !sentCardIds.has(cardStateKey) &&
                    !draftSavedCardIds.has(cardStateKey);
                  const choiceKey = variantIndex === 0 ? "d1" : "d2";
                  const cleanPhone = (pCard.recipient || "").replace(/[^0-9]/g, "");
                  const isGmailCard = pCard.channel?.toLowerCase() === "gmail";
                  const cardReplyAllCc = isGmailCard ? (pCard.replyAllCc ?? []) : [];
                  const baseDefaultCc = isGmailCard ? (pCard.defaultCc ?? []) : [];
                  const baseDefaultBcc = isGmailCard ? (pCard.defaultBcc ?? []) : [];
                  const replyAllOn =
                    replyAllCardOverrides[cardStateKey] ??
                    (cardReplyAllCc.length > 0 &&
                      cardReplyAllCc.every((a) =>
                        baseDefaultCc.some((d) => d.toLowerCase() === a.toLowerCase())
                      ));
                  const effectiveCc = replyAllOn
                    ? Array.from(new Set([...baseDefaultCc, ...cardReplyAllCc]))
                    : baseDefaultCc.filter(
                        (d) =>
                          replyAllCardOverrides[cardStateKey] !== false ||
                          !cardReplyAllCc.some((a) => a.toLowerCase() === d.toLowerCase())
                      );
                  const ccQuery = effectiveCc.length > 0 ? `&cc=${encodeURIComponent(effectiveCc.join(","))}` : "";
                  const bccQuery = baseDefaultBcc.length > 0 ? `&bcc=${encodeURIComponent(baseDefaultBcc.join(","))}` : "";

                  const dynamicExternalUrl =
                    pCard.channel?.toLowerCase() === "whatsapp" && cleanPhone
                      ? `https://wa.me/${cleanPhone}?text=${encodeURIComponent(activeDraftBody)}`
                      : isGmailCard && pCard.recipient
                        ? `https://mail.google.com/mail/?view=cm&fs=1&to=${encodeURIComponent(pCard.recipient)}${ccQuery}${bccQuery}&su=${encodeURIComponent(pCard.subject || "Maintenance Update")}&body=${encodeURIComponent(activeDraftBody)}`
                        : pCard.externalUrl;

                  return (
                    <div className="space-y-2.5 min-w-0">
                      <div className="flex flex-wrap items-center justify-between text-[11.5px] gap-2 min-w-0">
                        <div className="flex items-center gap-2 min-w-0 flex-1">
                          <span className="w-1.5 h-1.5 rounded-full bg-orange-500 shrink-0" />
                          <span
                            className={cn(
                              "font-semibold capitalize shrink-0",
                              cardDark ? "text-[#CBD5E1]" : "text-[#334155]"
                            )}
                          >
                            Draft · {pCard.channel || "WhatsApp"}
                          </span>
                          {pCard.unitLabel && (
                            <span className={cn("font-semibold truncate min-w-0", cardDark ? "text-[#F3F4F6]" : "text-[#0F172A]")}>
                              · {pCard.unitLabel}
                            </span>
                          )}
                        </div>
                        <span className="font-mono text-[10.5px] truncate max-w-full text-right">
                          {pCard.recipient ? (
                            <span className={cardDark ? "text-[#94A3B8]" : "text-[#6B7280]"}>
                              To: {pCard.recipient}
                              {effectiveCc.length > 0 && ` · Cc: ${effectiveCc.join(", ")}`}
                              {baseDefaultBcc.length > 0 && ` · Bcc: ${baseDefaultBcc.join(", ")}`}
                              {isGmailCard && pCard.recipientsEditable !== false && effectiveCc.length === 0 && baseDefaultBcc.length === 0 && " · Cc / Bcc on Send"}
                            </span>
                          ) : (
                            <span className={cn("font-sans text-[10px] font-semibold", cardDark ? "text-amber-400" : "text-amber-700")}>
                              {pCard.channel?.toLowerCase() === "gmail" ? "⚠️ No recipient email on file" : "⚠️ No recipient phone on file"}
                            </span>
                          )}
                        </span>
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2">
                        {rawVariants.length > 1 ? (
                          <div className="flex flex-wrap items-center gap-1.5">
                            {rawVariants.map((_, vIdx) => {
                              const isSelected = variantIndex === vIdx;
                              return (
                                <button
                                  key={vIdx}
                                  type="button"
                                  onClick={() => setSelectedDraftVariants((prev) => ({ ...prev, [cardStateKey]: vIdx }))}
                                  className={cn(
                                    "px-2.5 py-1 text-[11.5px] rounded-full transition-colors cursor-pointer",
                                    isSelected
                                      ? cardDark
                                        ? "bg-white/12 text-white font-semibold"
                                        : "bg-slate-900 text-white font-semibold"
                                      : cardDark
                                        ? "text-[#94A3B8] hover:text-white"
                                        : "text-[#64748B] hover:text-[#0F172A]"
                                  )}
                                >
                                  <span>{vIdx === 0 ? "Option 1" : "Option 2"}</span>
                                </button>
                              );
                            })}
                          </div>
                        ) : (
                          <span />
                        )}
                        {isDraftPending && (
                          <button
                            type="button"
                            onClick={() => {
                              setEditingDraftCards((prev) => {
                                const next = new Set(prev);
                                if (next.has(cardStateKey)) next.delete(cardStateKey);
                                else next.add(cardStateKey);
                                return next;
                              });
                            }}
                            className={cn(
                              "inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium transition-colors cursor-pointer",
                              isEditingThisDraft
                                ? cardDark
                                  ? "bg-white/12 text-white"
                                  : "bg-slate-900 text-white"
                                : cardDark
                                  ? "text-[#94A3B8] hover:text-white hover:bg-white/6"
                                  : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-200/60"
                            )}
                          >
                            {isEditingThisDraft ? (
                              <>
                                <Check className="w-3 h-3" />
                                <span>Done</span>
                              </>
                            ) : (
                              <>
                                <Pencil className="w-3 h-3" />
                                <span>Edit</span>
                              </>
                            )}
                          </button>
                        )}
                      </div>

                      {isGmailCard && pCard.subject && (
                        <div className={cn("text-[12px] font-medium break-words", cardDark ? "text-[#CBD5E1]" : "text-[#334155]")}>
                          <span className={cardDark ? "text-[#94A3B8]" : "text-[#64748B]"}>Subject: </span>
                          {pCard.subject}
                        </div>
                      )}

                      {isEditingThisDraft && isDraftPending ? (
                        <textarea
                          value={activeDraftBody}
                          onChange={(e) =>
                            setEditingDraftBodies((prev) => ({
                              ...prev,
                              [draftEditKey]: e.target.value,
                            }))
                          }
                          rows={Math.min(10, Math.max(4, activeDraftBody.split("\n").length + 1))}
                          aria-label="Edit draft message"
                          className={cn(
                            "w-full rounded-lg border px-3 py-2 text-[13px] leading-relaxed font-sans outline-none resize-y",
                            cardDark
                              ? "bg-[#0F141A] border-[#2B3440] text-[#F8FAFC] focus:border-[#3B82F6]"
                              : "bg-white border-[#CBD5E1] text-[#0F172A] focus:border-[#1a73e8]"
                          )}
                        />
                      ) : (
                        <div className={cn("text-[13px] whitespace-pre-line leading-relaxed font-sans break-words [overflow-wrap:anywhere]", innerBoxCls, cardDark ? "text-[#E2E8F0]" : "text-[#1E293B]")}>
                          {activeDraftBody || "(Draft empty)"}
                        </div>
                      )}

                      <div className="pt-1 flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          {sentCardIds.has(cardStateKey) ? (
                            <div className={cn("flex items-center gap-1.5 text-[11.5px] font-medium py-1", cardDark ? "text-emerald-400" : "text-emerald-700")}>
                              <Check className="w-4 h-4 stroke-[2.5]" />
                              <span>Dispatched to {pCard.channel || "WhatsApp"}</span>
                            </div>
                          ) : unconfirmed[cardStateKey] ? (
                            <div className="text-[11.5px] font-medium py-1">{unconfirmed[cardStateKey]}</div>
                          ) : sendProblems[cardStateKey] ? (
                            <div className="flex flex-wrap items-center gap-2 py-1">
                              <span className={cn("text-[11px]", cardDark ? "text-rose-400" : "text-rose-600")}>
                                {sendProblems[cardStateKey]}
                              </span>
                              {/gmail|GMAIL_REPLY_SEND_CREDENTIALS_FILE|not configured/i.test(sendProblems[cardStateKey]) && (
                                <button
                                  type="button"
                                  onClick={() => handleNavigate("/settings?group=connections")}
                                  className="text-[11px] text-[#1a73e8] hover:underline cursor-pointer font-semibold"
                                >
                                  Connect Google
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() =>
                                  setPendingDraftConfirm({
                                    cardStateKey,
                                    actionId: pCard?.actionId,
                                    caseId: pCard?.caseId,
                                    choiceKey,
                                    body: activeDraftBody,
                                    channel: pCard?.channel || "whatsapp",
                                    recipient: pCard?.recipient || "",
                                    recipientsEditable: pCard?.recipientsEditable,
                                    subject: pCard?.subject || undefined,
                                    initialCc: effectiveCc,
                                    initialBcc: baseDefaultBcc,
                                    replyAllCc: cardReplyAllCc,
                                  })
                                }
                                className="text-[11px] text-[#1a73e8] hover:underline cursor-pointer font-semibold"
                              >
                                Retry
                              </button>
                            </div>
                          ) : draftSavedCardIds.has(cardStateKey) ? (
                            <div className={cn("flex items-center gap-1.5 text-[11.5px] font-medium py-1", cardDark ? "text-slate-300" : "text-slate-700")}>
                              <Check className="w-4 h-4 stroke-[2]" />
                              <span>Draft saved in Gmail (not sent)</span>
                            </div>
                          ) : sendErrorCardIds.has(cardStateKey) ? (
                            <div className="flex items-center gap-2">
                              <span className={cn("text-[11px]", cardDark ? "text-rose-400" : "text-rose-600")}>Failed to dispatch draft.</span>
                              <button
                                type="button"
                                onClick={() =>
                                  setPendingDraftConfirm({
                                    cardStateKey,
                                    actionId: pCard?.actionId,
                                    caseId: pCard?.caseId,
                                    choiceKey,
                                    body: activeDraftBody,
                                    channel: pCard?.channel || "whatsapp",
                                    recipient: pCard?.recipient || "",
                                    recipientsEditable: pCard?.recipientsEditable,
                                    subject: pCard?.subject || undefined,
                                    initialCc: effectiveCc,
                                    initialBcc: baseDefaultBcc,
                                    replyAllCc: cardReplyAllCc,
                                  })
                                }
                                className="text-[11px] text-[#1a73e8] hover:underline cursor-pointer font-semibold"
                              >
                                Retry
                              </button>
                            </div>
                          ) : pCard.status && pCard.status !== "pending" ? (
                            <div className={cn("flex items-center gap-1.5 text-[11.5px] font-medium py-1 capitalize", cardDark ? "text-[#94A3B8]" : "text-[#6B7280]")}>
                              <span>Status: {pCard.status}</span>
                            </div>
                          ) : (
                            <div className="flex flex-wrap items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() =>
                                  setPendingDraftConfirm({
                                    cardStateKey,
                                    actionId: pCard?.actionId,
                                    caseId: pCard?.caseId,
                                    choiceKey,
                                    body: activeDraftBody,
                                    channel: pCard?.channel || "whatsapp",
                                    recipient: pCard?.recipient || "",
                                    recipientsEditable: pCard?.recipientsEditable,
                                    subject: pCard?.subject || undefined,
                                    initialCc: effectiveCc,
                                    initialBcc: baseDefaultBcc,
                                    replyAllCc: cardReplyAllCc,
                                  })
                                }
                                disabled={
                                  sendingCardId === cardStateKey ||
                                  (!pCard?.recipient && pCard?.channel?.toLowerCase() !== "gmail")
                                }
                                className="px-3 py-1.5 rounded-[7px] bg-[#1a73e8] hover:bg-[#1557b0] text-[#FFFFFF] font-semibold text-[11.5px] flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                                title={
                                  !pCard?.recipient
                                    ? isGmailCard
                                      ? "Choose recipients and send"
                                      : "Cannot dispatch: recipient is missing"
                                    : "Approve and send"
                                }
                              >
                                {sendingCardId === cardStateKey ? (
                                  <>
                                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                    <span>Sending...</span>
                                  </>
                                ) : (
                                  <>
                                    <SendHorizontal className="w-3.5 h-3.5" />
                                    <span>Accept and send</span>
                                  </>
                                )}
                              </button>
                              {isGmailCard && pCard.recipientsEditable !== false && cardReplyAllCc.length > 0 && (
                                <button
                                  type="button"
                                  onClick={() =>
                                    setReplyAllCardOverrides((prev) => ({
                                      ...prev,
                                      [cardStateKey]: !replyAllOn,
                                    }))
                                  }
                                  className={cn(
                                    "px-2.5 py-1.5 rounded-[7px] text-[11px] font-medium flex items-center gap-1 border transition-colors cursor-pointer",
                                    replyAllOn
                                      ? cardDark
                                        ? "bg-zinc-200 text-zinc-900 border-zinc-200"
                                        : "bg-[#0A0A0A] text-white border-[#0A0A0A]"
                                      : cardDark
                                        ? "bg-[#181818] hover:bg-[#222222] text-[#CBD5E1] border-[#262626]"
                                        : "bg-white hover:bg-[#F3F4F6] text-[#374151] border-[#E5E7EB]"
                                  )}
                                  title={`Toggle Reply All (Cc: ${cardReplyAllCc.join(", ")})`}
                                >
                                  <ReplyAll className="w-3 h-3" />
                                  <span>{replyAllOn ? `Reply All (${cardReplyAllCc.length})` : `Reply All (+${cardReplyAllCc.length})`}</span>
                                </button>
                              )}
                            </div>
                          )}

                          {dynamicExternalUrl && (
                            <button
                              type="button"
                              onClick={() => window.open(dynamicExternalUrl, "_blank", "noopener,noreferrer")}
                              className={cn(
                                "px-2.5 py-1.5 rounded-[7px] font-medium text-[11.5px] flex items-center gap-1.5 transition-all cursor-pointer border",
                                pCard.channel?.toLowerCase() === "whatsapp"
                                  ? cardDark
                                    ? "bg-[#25D366]/15 hover:bg-[#25D366]/25 text-[#25D366] border-[#25D366]/30 shadow-sm"
                                    : "bg-[#25D366]/10 hover:bg-[#25D366]/20 text-[#128C7E] border-[#25D366]/30 shadow-xs"
                                  : cardDark
                                    ? "bg-red-500/15 hover:bg-red-500/25 text-red-400 border-red-500/30 shadow-sm"
                                    : "bg-red-50 hover:bg-red-100 text-red-600 border-red-200 shadow-xs"
                              )}
                              title={`Open pre-filled draft in ${pCard.channel?.toLowerCase() === "whatsapp" ? "WhatsApp" : "Gmail"}`}
                            >
                              {pCard.channel?.toLowerCase() === "whatsapp" ? (
                                <MessageSquare className="w-3.5 h-3.5" />
                              ) : (
                                <Mail className="w-3.5 h-3.5" />
                              )}
                              <span>Open in {pCard.channel?.toLowerCase() === "whatsapp" ? "WhatsApp" : "Gmail"}</span>
                              <ExternalLink className="w-3 h-3 opacity-70" />
                            </button>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-2.5">
                          {pCard.threadSearchUrl && (
                            <button
                              type="button"
                              onClick={() => {
                                if (pCard.threadSearchUrl) {
                                  window.open(pCard.threadSearchUrl, "_blank", "noopener,noreferrer");
                                }
                              }}
                              className={cn(
                                "text-[11px] flex items-center gap-1 transition-colors cursor-pointer whitespace-nowrap",
                                cardDark ? "text-[#94A3B8] hover:text-[#E2E8F0]" : "text-[#6B7280] hover:text-[#0A0A0A]"
                              )}
                              title={`View thread history in ${pCard.channel?.toLowerCase() === "whatsapp" ? "WhatsApp" : "Gmail"}`}
                            >
                              <span>View Thread</span>
                              <ExternalLink className="w-3 h-3 shrink-0" />
                            </button>
                          )}

                          {(pCard?.targetUrl || pCard?.caseId) && (
                            <button
                              type="button"
                              onClick={() => {
                                const draftText = activeDraftBody ? encodeURIComponent(activeDraftBody) : "";
                                const baseTarget = pCard?.targetUrl || `/inbox?thread=case-${pCard?.caseId}`;
                                const urlWithDraft =
                                  draftText && !baseTarget.includes("draft=")
                                    ? `${baseTarget}${baseTarget.includes("?") ? "&" : "?"}draft=${draftText}`
                                    : baseTarget;
                                handleNavigate(urlWithDraft);
                              }}
                              className={cn(
                                "text-[11px] flex items-center gap-1 transition-colors cursor-pointer whitespace-nowrap",
                                cardDark ? "text-[#888888] hover:text-[#FFFFFF]" : "text-[#6B7280] hover:text-[#0A0A0A]"
                              )}
                            >
                              <span>Open in Inbox</span>
                              <ExternalLink className="w-3 h-3 shrink-0" />
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })()
              )}
            </div>
          );
        })}
      </div>
    );
  };

  const renderMessageSourcesAndLogic = (msg: AssistantMessage, cardDark: boolean) => {
    if (msg.sender !== "assistant" || msg.id === "initial-msg") return null;

    const validSteps = filterValidSteps(msg.steps);
    const sources = msg.sources || [];

    const dbSources = sources.filter((s) => s.kind === "data");
    const mailSources = sources.filter((s) => s.kind === "message");
    const docSources = sources.filter((s) => s.kind === "document");
    const webSources = sources.filter((s) => s.kind === "web");

    const totalUsed = dbSources.length + mailSources.length + docSources.length + webSources.length;
    if (totalUsed === 0) return null;

    const isExpanded = expandedSourcesMsgIds.has(msg.id);

    return (
      <div className="mb-2 select-none">
        {/* Small clean button on top */}
        <button
          type="button"
          onClick={() => toggleSources(msg.id)}
          className={cn(
            "inline-flex items-center gap-1.5 text-[11px] font-semibold transition-colors cursor-pointer py-0.5",
            cardDark
              ? "text-zinc-300 hover:text-white"
              : "text-zinc-700 hover:text-zinc-950"
          )}
        >
          <Layers className="w-3.5 h-3.5 opacity-90 text-zinc-500 dark:text-zinc-400" />
          <span>{totalUsed > 0 ? `See sources (${totalUsed})` : "See sources"}</span>
          {isExpanded ? (
            <ChevronUp className="w-3 h-3 opacity-80" />
          ) : (
            <ChevronDown className="w-3 h-3 opacity-80" />
          )}
        </button>

        {/* Clean, high-contrast, structured list */}
        {isExpanded && (
          <div className="mt-1.5 pl-3 border-l border-zinc-300 dark:border-zinc-700 space-y-1.5 text-[11.5px] py-0.5 text-zinc-800 dark:text-zinc-200">
            {dbSources.length > 0 && (
              <div className="flex items-start gap-1.5">
                <Database className="w-3.5 h-3.5 mt-0.5 text-blue-600 dark:text-blue-400 shrink-0" />
                <div className="leading-snug">
                  <span className="font-semibold text-zinc-900 dark:text-zinc-100">Database: </span>
                  {dbSources.map((s, idx) => (
                    <span key={idx}>
                      {s.href ? (
                        <a href={s.href} target="_blank" rel="noopener noreferrer" className="underline hover:text-blue-600 dark:hover:text-blue-400 font-medium">
                          {s.label}
                        </a>
                      ) : (
                        s.label
                      )}
                      {idx < dbSources.length - 1 ? ", " : ""}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {mailSources.length > 0 && (
              <div className="flex items-start gap-1.5">
                <Mail className="w-3.5 h-3.5 mt-0.5 text-purple-600 dark:text-purple-400 shrink-0" />
                <div className="leading-snug">
                  <span className="font-semibold text-zinc-900 dark:text-zinc-100">Email: </span>
                  {mailSources.map((s, idx) => (
                    <span key={idx}>
                      {s.href ? (
                        <a
                          href={s.href}
                          onClick={(e) => {
                            if (s.href?.startsWith("/")) {
                              e.preventDefault();
                              handleNavigate(s.href);
                            }
                          }}
                          className="underline hover:text-purple-600 dark:hover:text-purple-400 font-medium"
                        >
                          {s.label}
                        </a>
                      ) : (
                        s.label
                      )}
                      {idx < mailSources.length - 1 ? ", " : ""}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {docSources.length > 0 && (
              <div className="flex items-start gap-1.5">
                <FileText className="w-3.5 h-3.5 mt-0.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <div className="leading-snug">
                  <span className="font-semibold text-zinc-900 dark:text-zinc-100">Documents: </span>
                  {docSources.map((s, idx) => (
                    <span key={idx}>
                      {s.href ? (
                        <a href={s.href} target="_blank" rel="noopener noreferrer" className="underline hover:text-emerald-600 dark:hover:text-emerald-400 font-medium">
                          {s.label}
                        </a>
                      ) : (
                        s.label
                      )}
                      {idx < docSources.length - 1 ? ", " : ""}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {webSources.length > 0 && (
              <div className="flex items-start gap-1.5">
                <Globe className="w-3.5 h-3.5 mt-0.5 text-sky-600 dark:text-sky-400 shrink-0" />
                <div className="leading-snug min-w-0">
                  <span className="font-semibold text-zinc-900 dark:text-zinc-100">Web: </span>
                  <ul className="mt-0.5 space-y-0.5">
                    {webSources.map((s, idx) => {
                      const tag = trustTag(s);
                      return (
                        <li key={idx} className="flex flex-wrap items-baseline gap-x-1.5 min-w-0">
                          {tag && (
                            <span
                              title={tag.hint}
                              className={cn(
                                "shrink-0 rounded border px-1 py-px text-[9.5px] font-semibold uppercase tracking-wide",
                                s.trust === "official"
                                  ? "border-emerald-500/50 text-emerald-700 dark:text-emerald-400"
                                  : s.trust === "reference"
                                    ? "border-sky-500/50 text-sky-700 dark:text-sky-400"
                                    : "border-amber-500/60 text-amber-700 dark:text-amber-400"
                              )}
                            >
                              {tag.text}
                            </span>
                          )}
                          {s.href ? (
                            <a href={s.href} target="_blank" rel="noopener noreferrer" className="underline hover:text-sky-600 dark:hover:text-sky-400 font-medium break-words min-w-0">
                              {s.label}
                            </a>
                          ) : (
                            <span className="break-words min-w-0">{s.label}</span>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              </div>
            )}

            {validSteps.length > 0 && (
              <div className="flex items-start gap-1.5 text-zinc-600 dark:text-zinc-400">
                <Check className="w-3.5 h-3.5 mt-0.5 opacity-60 shrink-0" />
                <div className="leading-snug">
                  <span className="font-medium text-zinc-700 dark:text-zinc-300">Steps: </span>
                  <span>{validSteps.join(" · ")}</span>
                </div>
              </div>
            )}

            {totalUsed === 0 && validSteps.length === 0 && (
              <div className="text-zinc-500 dark:text-zinc-400">
                Portfolio database (units, leases, tickets)
              </div>
            )}
          </div>
        )}
      </div>
    );
  };

  const renderMessageSteps = renderMessageSourcesAndLogic;

  const renderLiveThinking = () => {
    if (!isTyping) return null;
    const phrase = liveStatus.label || "Analyzing request...";
    const etaText = formatEtaLabel(liveStatus, nowTickMs);

    return (
      <div className="flex flex-col gap-1 py-1.5 px-0.5 select-none animate-in fade-in duration-200">
        <div className="flex items-center gap-2 text-xs text-zinc-500 dark:text-zinc-400">
          <Loader2 className="w-3.5 h-3.5 animate-spin text-zinc-400 dark:text-zinc-500 shrink-0" />
          <span className="font-sans font-normal">{phrase}</span>
          {etaText && (
            <span className="font-mono text-[11px] text-zinc-400 dark:text-zinc-500 shrink-0">
              · {etaText}
            </span>
          )}
        </div>
        {liveSteps.length > 0 && (
          <div className="ml-5 space-y-1 border-l border-zinc-200 dark:border-zinc-700/60 pl-2 text-[11px] text-zinc-500 dark:text-zinc-400">
            {liveSteps.map((s, idx) => (
              <div key={idx} className="flex items-center gap-1.5">
                <Check className="w-3 h-3 text-zinc-400 shrink-0" />
                <span>{s}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  };

  const renderMessageActions = (msg: AssistantMessage, cardDark: boolean, isMobileGlass: boolean = false) => {
    if (!msg.actions || msg.actions.length === 0) return null;
    const filteredActions = msg.actions
      .filter((act, idx, arr) => arr.findIndex((a) => a.label === act.label || (act.payload && a.payload === act.payload)) === idx)
      .filter((act) => {
        if (msg.previewCard && act.actionType === "navigate") {
          const actLow = act.label.toLowerCase();
          if (actLow.includes("money") && msg.previewCard.type === "financial_item") return false;
          if (actLow.includes("maintenance") && msg.previewCard.type === "case_summary") return false;
          if (actLow.includes("inbox") && msg.previewCard.type === "draft_message") return false;
          if (actLow.includes("approvals") && msg.previewCard.type === "draft_message") return false;
          if (
            (msg.previewCard.type === "data_table" || msg.previewCard.type === "tenant_lease") &&
            msg.previewCard.targetUrl &&
            act.payload === msg.previewCard.targetUrl
          ) {
            return false;
          }
        }
        return true;
      });

    if (filteredActions.length === 0) return null;

    const queryActions = filteredActions.filter((a) => a.actionType === "query");
    const nonQueryActions = filteredActions.filter((a) => a.actionType !== "query");
    const isOtherOpen = activeOtherMsgId === msg.id;

    const submitOtherInput = () => {
      const val = otherInputText.trim();
      if (!val || isTyping) return;
      setActiveOtherMsgId(null);
      setOtherInputText("");
      void handleSendQuery(val);
    };

    return (
      <div className="flex flex-col gap-2 mt-1.5 w-full min-w-0">
        {queryActions.length > 0 && (
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              {queryActions.map((act, idx) => (
                <button
                  key={`q-${idx}`}
                  type="button"
                  disabled={isTyping}
                  onClick={() => {
                    setActiveOtherMsgId(null);
                    handleActionClick(act);
                  }}
                  className={cn(
                    "px-3 py-1.5 rounded-full text-[12px] font-medium border transition-colors cursor-pointer disabled:opacity-50",
                    act.isPrimary
                      ? isMobileGlass
                        ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200 hover:bg-cyan-500/30"
                        : cardDark
                          ? "bg-[#1E293B] border-[#3B82F6]/50 text-[#93C5FD] hover:bg-[#243247]"
                          : "bg-[#EFF6FF] border-[#BFDBFE] text-[#1D4ED8] hover:bg-[#DBEAFE]"
                      : isMobileGlass
                        ? "bg-white/8 border-white/15 text-white/90 hover:bg-white/14"
                        : cardDark
                          ? "bg-[#151A20] border-[#262F3A] text-[#CBD5E1] hover:bg-[#1E252E]"
                          : "bg-[#F8FAFC] border-[#E2E8F0] text-[#334155] hover:bg-[#F1F5F9]"
                  )}
                >
                  {t(act.label)}
                </button>
              ))}
              <button
                type="button"
                disabled={isTyping}
                onClick={() => {
                  if (isOtherOpen) {
                    setActiveOtherMsgId(null);
                    setOtherInputText("");
                  } else {
                    setActiveOtherMsgId(msg.id);
                    setOtherInputText("");
                  }
                }}
                className={cn(
                  "px-3 py-1.5 rounded-full text-[12px] font-medium border border-dashed transition-colors cursor-pointer disabled:opacity-50 inline-flex items-center gap-1",
                  isOtherOpen
                    ? cardDark
                      ? "bg-[#1E293B] border-[#3B82F6] text-white"
                      : "bg-slate-900 border-slate-900 text-white"
                    : isMobileGlass
                      ? "bg-transparent border-white/25 text-white/80 hover:text-white hover:bg-white/10"
                      : cardDark
                        ? "bg-transparent border-[#334155] text-[#94A3B8] hover:text-white hover:border-[#475569]"
                        : "bg-transparent border-[#CBD5E1] text-[#475569] hover:text-[#0F172A] hover:border-[#94A3B8]"
                )}
              >
                <Pencil className="w-3 h-3" />
                <span>{language === "nl" ? "Anders…" : "Other…"}</span>
              </button>
            </div>

            {isOtherOpen && (
              <div className="flex items-center gap-1.5 max-w-md">
                <input
                  type="text"
                  autoFocus
                  value={otherInputText}
                  onChange={(e) => setOtherInputText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      submitOtherInput();
                    } else if (e.key === "Escape") {
                      setActiveOtherMsgId(null);
                      setOtherInputText("");
                    }
                  }}
                  placeholder={language === "nl" ? "Typ uw eigen antwoord..." : "Type your own answer..."}
                  aria-label={language === "nl" ? "Typ uw eigen antwoord" : "Type your own answer"}
                  className={cn(
                    "flex-1 min-w-0 rounded-xl border px-3 py-1.5 text-[12.5px] outline-none",
                    cardDark
                      ? "bg-[#151A20] border-[#334155] text-white placeholder:text-[#64748B] focus:border-[#3B82F6]"
                      : "bg-white border-[#CBD5E1] text-[#0F172A] placeholder:text-[#94A3B8] focus:border-[#1a73e8]"
                  )}
                />
                <button
                  type="button"
                  disabled={!otherInputText.trim() || isTyping}
                  onClick={submitOtherInput}
                  aria-label="Send answer"
                  className="h-8 w-8 rounded-xl bg-[#1a73e8] hover:bg-[#1557b0] text-white flex items-center justify-center shrink-0 transition-colors cursor-pointer disabled:opacity-40"
                >
                  <ArrowUp className="w-4 h-4" />
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setActiveOtherMsgId(null);
                    setOtherInputText("");
                  }}
                  aria-label="Cancel custom answer"
                  className={cn(
                    "h-8 w-8 rounded-xl flex items-center justify-center shrink-0 transition-colors cursor-pointer",
                    cardDark ? "text-[#94A3B8] hover:text-white hover:bg-white/8" : "text-[#64748B] hover:text-[#0F172A] hover:bg-slate-100"
                  )}
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              </div>
            )}
          </div>
        )}

        {nonQueryActions.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {nonQueryActions.map((act, idx) => {
          const isMemApprove = act.actionType === "approve_memory";
          const isMemActivating = isMemApprove && approvingMemoryId === act.payload;
          const isMemActivated =
            isMemApprove &&
            (approvedMemoryIds.has(act.payload) || (msg.previewCard?.actionId && approvedMemoryIds.has(msg.previewCard.actionId)));

          // a calendar button (add or move a visit) says what came of his click, and cannot be clicked twice
          const calendarKey = act.actionType === "approve_calendar" ? act.payload : null;
          const calendarProblem = calendarKey ? calendarProblems[calendarKey] : "";

          if (calendarKey && approvedCalendarIds.has(calendarKey)) {
            return (
              <button
                key={idx}
                type="button"
                disabled
                className="px-3 py-1.5 rounded-[8px] text-[12px] font-semibold flex items-center gap-1.5 bg-[#0F291E] border border-emerald-500/30 text-emerald-400 cursor-default"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Calendar updated</span>
              </button>
            );
          }
          if (calendarProblem) {
            return (
              <p key={idx} role="alert" className={cn("text-[11.5px]", cardDark ? "text-red-400" : "text-red-700")}>
                {calendarProblem}
              </p>
            );
          }

          if (isMemActivated) {
            return (
              <button
                key={idx}
                type="button"
                disabled
                className="px-3 py-1.5 rounded-[8px] text-[12px] font-semibold flex items-center gap-1.5 bg-[#0F291E] border border-emerald-500/30 text-emerald-400 cursor-default"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Rule Activated</span>
              </button>
            );
          }

          const isApprovalCta = act.actionType === "approve_memory" || act.actionType === "approve_calendar";
          return (
            <button
              key={idx}
              type="button"
              onClick={() => handleActionClick(act)}
              disabled={isMemActivating}
              className={cn(
                "transition-colors flex items-center gap-1 cursor-pointer disabled:opacity-50",
                isApprovalCta
                  ? "px-3.5 py-1.5 rounded-[10px] text-[12px] font-semibold bg-[#1a73e8] hover:bg-[#1557b0] text-white"
                  : isMobileGlass
                    ? "text-[12.5px] font-medium text-cyan-300 hover:text-cyan-200 py-0.5"
                    : cardDark
                      ? "text-[12.5px] font-medium text-[#60a5fa] hover:text-[#93c5fd] hover:underline underline-offset-4 py-0.5"
                      : "text-[12.5px] font-medium text-[#1a73e8] hover:text-[#1557b0] hover:underline underline-offset-4 py-0.5"
              )}
            >
              {isMemActivating ? (
                <>
                  <Loader2 className="w-3 h-3 animate-spin" />
                  <span>Activating...</span>
                </>
              ) : (
                <>
                  <span>{t(act.label)}</span>
                  <CornerDownRight className="w-3 h-3 opacity-80" />
                </>
              )}
            </button>
          );
        })}
          </div>
        )}
      </div>
    );
  };

  if (!isOpen) return null;

  const isVoiceActive = voiceStageOpen || isListening;
  const composerFormClassName = cn(
    "border rounded-2xl px-3.5 pt-2.5 pb-2 flex flex-col gap-1.5 transition-all duration-150",
    isDark
      ? "bg-[#1B222C] border-[#334155] shadow-[0_6px_22px_-4px_rgba(0,0,0,0.6)] focus-within:bg-[#202937] focus-within:border-[#3B82F6] focus-within:ring-3 focus-within:ring-[#3B82F6]/20"
      : "bg-[#EEF3F9] border-[#CBD5E1] shadow-[0_4px_18px_-4px_rgba(15,23,42,0.12)] focus-within:bg-[#F7FAFF] focus-within:border-[#1a73e8] focus-within:ring-3 focus-within:ring-[#1a73e8]/15 focus-within:shadow-[0_6px_22px_-4px_rgba(26,115,232,0.18)]"
  );
  const composerTextareaClassName = cn(
    "w-full min-h-[24px] bg-transparent outline-none resize-none overflow-hidden leading-relaxed",
    isDark
      ? "text-[#F8FAFC] placeholder:text-[#94A3B8]"
      : "text-[#0F172A] placeholder:text-[#475569]"
  );

  const renderComposerVoiceControl = (desktopCompact: boolean) => {
    if (isVoiceActive) {
      return (
        <button
          type="button"
          onClick={() => toggleVoiceInput()}
          className={cn(
            "group/voice relative inline-flex items-center justify-center rounded-full border transition-all cursor-pointer shrink-0",
            desktopCompact ? "h-8 min-w-[60px] px-2.5" : "h-9 min-w-[66px] px-3",
            isDark
              ? "bg-[#FF7A14]/15 border-[#FF7A14]/50 hover:bg-[#FF7A14]/25"
              : "bg-[#FF7A14]/12 border-[#FF7A14]/45 hover:bg-[#FF7A14]/20"
          )}
          title={language === "nl" ? "Stop spraakinvoer" : "Stop voice input"}
          aria-label="Stop voice input"
        >
          <span className="transition-all duration-150 opacity-100 scale-100 group-hover/voice:opacity-0 group-hover/voice:scale-75 flex items-center justify-center">
            <VoiceWaveform active={isVoiceActive} isDark={isDark} compact />
          </span>
          <span className="absolute inset-0 flex items-center justify-center transition-all duration-150 opacity-0 scale-75 group-hover/voice:opacity-100 group-hover/voice:scale-100 text-[#FF7A14]">
            <Square className="w-3.5 h-3.5 fill-current" />
          </span>
        </button>
      );
    }

    return (
      <button
        type="button"
        onClick={() => toggleVoiceInput()}
        className={cn(
          "rounded-full transition-colors cursor-pointer flex items-center justify-center shrink-0",
          desktopCompact ? "p-1.5" : "p-2",
          isDark
            ? "text-[#94A3B8] hover:text-white hover:bg-white/10"
            : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-200/80"
        )}
        title={language === "nl" ? "Spraakinvoer" : "Voice input"}
        aria-label="Voice input"
      >
        <Mic className={cn("stroke-[2]", desktopCompact ? "w-4 h-4" : "w-4.5 h-4.5")} />
      </button>
    );
  };

  const renderComposerActionRow = (desktopCompact: boolean) => (
    <div className="flex items-center justify-between gap-2 pt-0.5">
      <div className="min-w-0 flex-1">
        {voiceError && (
          <span className="text-[11px] text-amber-600 dark:text-amber-400 font-medium block truncate">
            {voiceError}
          </span>
        )}
      </div>

      {/* Right: Voice Orb / Mic paired next to Send button */}
      <div className="flex items-center gap-1.5 shrink-0">
        {renderComposerVoiceControl(desktopCompact)}
        <button
          type="submit"
          disabled={!inputQuery.trim() || isTyping}
          className={cn(
            "rounded-full flex items-center justify-center transition-all cursor-pointer shrink-0",
            desktopCompact ? "w-7 h-7" : "w-8 h-8",
            inputQuery.trim()
              ? "bg-[#1a73e8] hover:bg-[#1557b0] text-white active:scale-95"
              : isDark
                ? "bg-white/8 text-[#475569] cursor-not-allowed"
                : "bg-slate-200/80 text-[#94A3B8] cursor-not-allowed"
          )}
          title="Send query"
        >
          <ArrowUp className={cn("stroke-[2.5]", desktopCompact ? "w-3.5 h-3.5" : "w-4 h-4")} />
        </button>
      </div>
    </div>
  );

  const renderAiDisclaimer = () => (
    <p
      className={cn(
        "text-center text-[11px] leading-tight select-none pt-2",
        isDark ? "text-[#64748B]" : "text-[#64748B]"
      )}
    >
      {t("agent.ai_disclaimer")}
    </p>
  );

  return (
    <>
      {/* ============================================================== */}
      {/* MOBILE SUPER AGENT (Unified clean light/dark theme for phones)  */}
      {/* ============================================================== */}
      <div
        className={cn(
          "md:hidden fixed inset-0 z-50 flex flex-col justify-between overflow-hidden font-sans select-text transition-colors animate-astra-drawer-open",
          isDark ? "bg-[#0E1113] text-[#F8FAFC]" : "bg-[#FFFFFF] text-[#0F172A]"
        )}
      >
        {/* Top Mobile Header Bar */}
        <div
          className={cn(
            "relative z-10 pt-[max(env(safe-area-inset-top),10px)] px-4 pb-2.5 border-b flex items-center justify-between gap-2 shrink-0",
            isDark ? "bg-[#0E1113] border-[#1A1F24]" : "bg-[#FFFFFF] border-[#ECECEF]"
          )}
        >
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setIsMobileMenuOpen(true)}
              className={cn(
                "w-9 h-9 rounded-lg flex items-center justify-center transition-colors cursor-pointer shrink-0",
                isDark
                  ? "text-[#CBD5E1] hover:text-white hover:bg-white/8"
                  : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-100"
              )}
              title="Menu & past conversations"
              aria-label="Conversation History"
            >
              <PanelLeft className="w-4.5 h-4.5" />
            </button>

            {(!isWelcomeState || isTyping) && (
              <AstraCharacter
                mood={voiceStageOpen || isListening ? "listening" : isTyping ? "thinking" : "idle"}
                size="sm"
                interactive={false}
              />
            )}

            <div className="flex items-center gap-1.5 min-w-0">
              <AstraWordmark
                variant={isDark ? "dark" : "light"}
                className="text-[14px] truncate"
              />
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0" title="Online" />
            </div>
          </div>

          <div className="flex items-center gap-1 shrink-0">
            <button
              type="button"
              onClick={superAgent.startNewChat}
              className={cn(
                "w-9 h-9 rounded-lg flex items-center justify-center transition-colors cursor-pointer",
                isDark
                  ? "text-[#CBD5E1] hover:text-white hover:bg-white/8"
                  : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-100"
              )}
              title="New Chat"
              aria-label="New Chat"
            >
              <Plus className="w-4.5 h-4.5" />
            </button>

            <button
              type="button"
              onClick={onClose}
              className={cn(
                "w-9 h-9 rounded-lg flex items-center justify-center transition-colors cursor-pointer",
                isDark
                  ? "text-[#94A3B8] hover:text-white hover:bg-white/8"
                  : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-100"
              )}
              title="Close Astra"
              aria-label="Close Astra"
            >
              <X className="w-4.5 h-4.5" />
            </button>
          </div>
        </div>

        {/* Mobile Main Body: Centered Hero Welcome Stage OR Clean Active Thread */}
        {isWelcomeState && !isTyping ? (
          <div className="relative z-10 flex-1 flex flex-col items-center justify-center text-center px-5 py-6 overflow-y-auto">
            <AstraCharacter
              mood={voiceStageOpen || isListening ? "listening" : "idle"}
              size="lg"
            />
            <h2
              className={cn(
                "mt-3 text-[21px] font-semibold tracking-[-0.02em] leading-snug balance",
                isDark ? "text-[#F8FAFC]" : "text-[#0F172A]"
              )}
            >
              {language === "nl"
                ? `Hoi ${firstUserName}, waar zullen we mee beginnen?`
                : `Hey ${firstUserName}, what should we tackle?`}
            </h2>

            {suggestedChips.length > 0 && (
              <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
                {suggestedChips.slice(0, 3).map((chip: string, idx: number) => (
                  <button
                    key={idx}
                    type="button"
                    disabled={isTyping}
                    onClick={() => handleSendQuery(chip)}
                    className={cn(
                      "px-3.5 py-2 rounded-full text-[12.5px] font-medium transition-colors cursor-pointer active:scale-95",
                      isDark
                        ? "bg-[#161C22] hover:bg-[#1E2630] text-[#CBD5E1]"
                        : "bg-[#F3F5F8] hover:bg-[#E8EEF6] text-[#334155]"
                    )}
                  >
                    {chip}
                  </button>
                ))}
              </div>
            )}
          </div>
        ) : (
          <div className="relative z-10 flex-1 overflow-y-auto px-4 py-4 space-y-5">
            {messages
              .filter((m) => m.id !== "initial-msg")
              .map((m) => (
                <div
                  key={m.id}
                  className={cn(
                    "w-full min-w-0 flex flex-col gap-1",
                    m.sender === "user" ? "items-end" : "items-start"
                  )}
                >
                  {m.sender === "user" ? (
                    <div className="flex items-end gap-2 max-w-[88%]">
                      <div
                        className={cn(
                          "px-4 py-2.5 rounded-2xl rounded-br-md text-[13.5px] leading-relaxed break-words [overflow-wrap:anywhere]",
                          isDark ? "bg-[#1E252D] text-[#F8FAFC]" : "bg-[#F1F5F9] text-[#0F172A]"
                        )}
                      >
                        <p className="whitespace-pre-line">{m.text}</p>
                      </div>
                      {userAvatarUrl && (
                        <div className="w-7 h-7 rounded-full overflow-hidden shrink-0 border border-slate-200 dark:border-slate-700">
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img
                            src={userAvatarUrl}
                            alt={effectiveUserName}
                            className="w-full h-full object-cover"
                          />
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="w-full flex items-start gap-2.5 min-w-0">
                      <div
                        className={cn(
                          "w-7 h-7 rounded-full overflow-hidden shrink-0 mt-0.5 flex items-center justify-center",
                          isDark ? "bg-[#161C22]" : "bg-[#FFF7ED]"
                        )}
                      >
                        <Image
                          src="/astra-head.png"
                          alt="Astra"
                          width={24}
                          height={24}
                          className="w-6 h-6 object-contain"
                        />
                      </div>
                      <div className="flex-1 space-y-3 min-w-0 text-[14px] leading-[1.6]">
                        {renderMessageSteps(m, isDark)}

                        <div
                          className={cn(
                            "leading-[1.65] select-text whitespace-pre-line break-words [overflow-wrap:anywhere] min-w-0 max-w-full",
                            isDark ? "text-[#E5E7EB]" : "text-[#0F172A]"
                          )}
                          dangerouslySetInnerHTML={{
                            __html: formatMarkdown(
                              m.id === "initial-msg" ? t("agent.welcome_sub", m.text) : m.text,
                              isDark
                            ),
                          }}
                        />

                        {language === "nl" && m.text.trim() && (
                          <TranslationToggle text={m.text} language="en" />
                        )}

                        {renderPreviewCardsBlock(m, isDark, false)}
                        {renderMessageActions(m, isDark, false)}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            {isTyping && renderLiveThinking()}
            <div ref={messagesEndRef} />
          </div>
        )}

        {/* Mobile Bottom Composer Dock */}
        <div className="relative z-10 px-3.5 pb-[max(env(safe-area-inset-bottom),18px)] pt-1.5 shrink-0">
          {!(messages.length === 0 || (messages.length === 1 && messages[0].id === "initial-msg")) &&
            !isTyping &&
            suggestedChips.length > 0 && (
              <div className="flex items-center gap-1.5 overflow-x-auto pb-2 scrollbar-none no-scrollbar">
                {suggestedChips.slice(0, 3).map((chip: string, idx: number) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => handleSendQuery(chip)}
                    className={cn(
                      "px-3 py-1 rounded-full text-[12px] font-medium whitespace-nowrap shrink-0 transition-colors cursor-pointer",
                      isDark
                        ? "bg-[#161C22] hover:bg-[#1E2630] text-[#94A3B8] hover:text-white"
                        : "bg-[#F3F5F8] hover:bg-[#E8EEF6] text-[#475569] hover:text-[#0F172A]"
                    )}
                  >
                    {chip}
                  </button>
                ))}
              </div>
            )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (voiceStageOpen || isListening) {
                stopListening();
                setVoiceStageOpen(false);
              }
              handleSendQuery(inputQuery);
            }}
            className={composerFormClassName}
          >
            <textarea
              ref={dockInputRef}
              rows={1}
              disabled={isTyping}
              value={inputQuery}
              onChange={(e) => {
                setInputQuery(e.target.value);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  if (isVoiceActive) {
                    stopListening();
                    setVoiceStageOpen(false);
                  }
                  handleSendQuery(inputQuery);
                }
              }}
              placeholder={
                isVoiceActive
                  ? language === "nl"
                    ? "Spreek nu — tekst verschijnt hier..."
                    : "Listening — speak cleanly into your mic..."
                  : t("agent.ask_placeholder")
              }
              className={cn("text-[14px]", composerTextareaClassName)}
            />
            {renderComposerActionRow(false)}
          </form>
          {renderAiDisclaimer()}
        </div>

        {/* ============================================================== */}
        {/* MOBILE SLIDE-OVER DRAWER (Theme-aware conversations & routes)  */}
        {/* ============================================================== */}
        {isMobileMenuOpen && (
          <div
            className={cn(
              "fixed inset-0 z-[60] flex flex-col justify-between p-5 pt-[max(env(safe-area-inset-top),18px)] pb-[max(env(safe-area-inset-bottom),18px)] animate-in fade-in slide-in-from-left-4 duration-200",
              isDark ? "bg-[#0A0C0E] text-[#F8FAFC]" : "bg-[#FBFBFA] text-[#0F172A]"
            )}
          >
            <div className="flex-1 min-h-0 flex flex-col">
              <div className="flex items-center justify-between pb-4 border-b border-[var(--line)]">
                <div className="flex items-center gap-2.5">
                  <div className="w-7 h-7 rounded-lg bg-[#0A1B2F] flex items-center justify-center p-1">
                    <Image
                      src="/images/hr-realestate-mark.png"
                      alt="HR"
                      width={20}
                      height={20}
                      className="w-5 h-5 object-contain"
                      priority
                    />
                  </div>
                  <span className="font-semibold text-[15px] tracking-tight">HR Real Estate</span>
                </div>

                <button
                  type="button"
                  onClick={() => setIsMobileMenuOpen(false)}
                  className={cn(
                    "w-9 h-9 rounded-lg flex items-center justify-center transition-colors cursor-pointer",
                    isDark ? "hover:bg-white/10 text-slate-300" : "hover:bg-slate-200/70 text-slate-700"
                  )}
                  title="Close menu"
                >
                  <X className="w-4.5 h-4.5" />
                </button>
              </div>

              {/* Navigation Links */}
              <nav className="grid grid-cols-2 gap-1.5 py-4 border-b border-[var(--line)]">
                {[
                  { label: "Dashboard", href: "/", icon: Home },
                  { label: "Messages", href: "/inbox", icon: MessageSquare },
                  { label: "Properties", href: "/properties", icon: Building2 },
                  { label: "Settings", href: "/settings", icon: UserRound },
                ].map((nav) => {
                  const Icon = nav.icon;
                  return (
                    <button
                      key={nav.href}
                      type="button"
                      onClick={() => {
                        setIsMobileMenuOpen(false);
                        onClose();
                        router.push(nav.href);
                      }}
                      className={cn(
                        "flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-[13.5px] font-medium transition-colors text-left cursor-pointer",
                        isDark ? "hover:bg-white/8 text-slate-200" : "hover:bg-slate-200/60 text-slate-800"
                      )}
                    >
                      <Icon className="w-4 h-4 opacity-70 shrink-0" />
                      <span>{nav.label}</span>
                    </button>
                  );
                })}
              </nav>

              {/* Past Conversations List */}
              <div className="pt-4 flex-1 min-h-0 flex flex-col">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2.5">
                  Conversations ({displayConversations.length})
                </div>
                <div className="space-y-1 overflow-y-auto flex-1 pr-1">
                  {displayConversations.length === 0 ? (
                    <div className="text-[13px] text-[var(--ink-3)] py-4">
                      No saved conversations yet.
                    </div>
                  ) : (
                    displayConversations.map((c) => {
                      const isActive = c.id === superAgent.currentConversationId;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => {
                            superAgent.selectConversation(c.id);
                            setIsMobileMenuOpen(false);
                          }}
                          className={cn(
                            "w-full flex items-center justify-between text-left text-[13.5px] px-3 py-2.5 rounded-xl transition-colors cursor-pointer",
                            isActive
                              ? isDark
                                ? "bg-white/10 text-white font-medium"
                                : "bg-[#EFF6FF] text-[#0F172A] font-medium"
                              : isDark
                                ? "text-slate-300 hover:bg-white/5"
                                : "text-slate-700 hover:bg-slate-200/50"
                          )}
                        >
                          <span className="truncate pr-3">{c.title}</span>
                          <span className="text-[11px] text-[var(--ink-3)] shrink-0">{c.date}</span>
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            </div>

            {/* Bottom Bar: Profile Avatar & New Chat Button */}
            <div className="flex items-center justify-between pt-4 border-t border-[var(--line)]">
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-9 h-9 rounded-full bg-[#0A1B2F] text-white flex items-center justify-center font-semibold text-xs overflow-hidden shrink-0">
                  {userAvatarUrl ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={userAvatarUrl} alt={effectiveUserName} className="w-full h-full object-cover" />
                  ) : (
                    <span>{firstUserName.slice(0, 2).toUpperCase()}</span>
                  )}
                </div>
                <span className="font-semibold text-[14px] truncate">{effectiveUserName}</span>
              </div>

              <button
                type="button"
                onClick={() => {
                  superAgent.startNewChat();
                  setIsMobileMenuOpen(false);
                }}
                className="bg-[#1a73e8] hover:bg-[#1557b0] text-white font-medium text-[13px] px-4 py-2 rounded-full flex items-center gap-1.5 shadow-xs active:scale-95 transition-all cursor-pointer shrink-0"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>New Chat</span>
              </button>
            </div>
          </div>
        )}
      </div>

      {/* ============================================================== */}
      {/* DESKTOP SUPER AGENT (100% original layout on md: and larger)   */}
      {/* ============================================================== */}
      <aside
        ref={panelRef}
        id="aiSidePanel"
        style={!isFullScreen ? { width: agentWidth } : undefined}
        className={cn(
          "hidden md:flex flex-col justify-between font-sans shrink-0 overflow-hidden transition-colors animate-astra-drawer-open",
          isDark ? "bg-[#0E1113]" : "bg-white",
          persistentShell
            ? isFullScreen
              ? "md:absolute md:inset-0 md:top-[58px] md:z-40 m-0 md:mr-[10px] md:mb-[10px] md:h-[calc(100%-68px)] rounded-[14px] border border-[#162B45] shadow-[0_2px_8px_rgba(0,0,0,0.2)]"
              : "md:absolute md:top-[58px] md:right-0 md:bottom-0 md:z-20 m-0 md:mr-[10px] md:mb-[10px] md:h-[calc(100%-68px)] rounded-[14px] border border-[#162B45] shadow-[0_2px_8px_rgba(0,0,0,0.2)]"
            : isFullScreen
              ? "absolute inset-0 z-30 m-0 mr-[10px] mb-[10px] h-[calc(100%-10px)] rounded-[14px] border border-[#162B45] shadow-[0_2px_8px_rgba(0,0,0,0.2)]"
              : "fixed inset-0 z-50 md:relative md:inset-auto md:z-10 shrink-0 m-0 md:mr-[10px] md:mb-[10px] h-full md:h-[calc(100%-10px)] rounded-[14px] border border-[#162B45] shadow-[0_2px_8px_rgba(0,0,0,0.2)]"
        )}
      >
        {/* Flying Hero Layer (GPU-composited arc flight from center stage into top-left header slot) */}
        {dockFlight && (
          <div
            ref={flyNodeRef}
            key={dockFlight.id}
            data-testid="astra-dock-flight"
            aria-hidden="true"
            className="pointer-events-none absolute z-40 will-change-transform origin-center flex items-center justify-center"
            style={{
              left: dockFlight.fromX,
              top: dockFlight.fromY,
              width: dockFlight.width,
              height: dockFlight.height,
            }}
          >
            <div className="relative w-[176px] h-[168px] flex items-center justify-center">
              <div className="absolute inset-4 rounded-full bg-orange-400/25 blur-2xl" />
              <Image
                src="/astra-head.png"
                alt=""
                width={176}
                height={176}
                priority
                className="relative w-[160px] h-[160px] object-contain drop-shadow-[0_14px_26px_rgba(255,122,20,0.42)]"
              />
            </div>
          </div>
        )}
        {!isFullScreen && (
          <ResizeHandle
            orientation="horizontal"
            ariaLabel="Resize Astra panel"
            className="absolute left-0 top-0 bottom-0 z-30"
            onDragDelta={(delta) => resizeAgentBy(-delta)}
            onDragEnd={commitAgentSize}
            onDoubleClick={resetAgentSize}
          />
        )}
        {/* 1. Header Bar with Clean Ghost Controls */}
        <div
          className={cn(
            "h-[52px] px-3.5 sm:px-4 border-b flex items-center justify-between flex-shrink-0 transition-colors",
            isDark ? "bg-[#0E1113] border-[#1A1F24]" : "bg-[#FFFFFF] border-[#ECECEF]",
            "max-md:bg-black/30 max-md:border-b max-md:border-white/10 max-md:backdrop-blur-xl max-md:pt-[env(safe-area-inset-top,0px)] max-md:h-[calc(52px+env(safe-area-inset-top,0px))]"
          )}
        >
          {/* Left: Mobile Back Button + 3D Astra Companion */}
          <div className="flex items-center gap-2 shrink-0">
            {/* Mobile Back Button */}
            <button
              onClick={onClose}
              className={cn(
                "md:hidden p-1.5 -ml-1 rounded-[8px] transition-colors cursor-pointer",
                isDark
                  ? "text-[#9CA3AF] hover:text-white hover:bg-[#1A1F24]"
                  : "text-[#6B7280] hover:text-[#0A0A0A] hover:bg-[#F0F0EE]",
                "max-md:text-white max-md:hover:bg-white/15"
              )}
              title="Back"
            >
              <ArrowLeft className="w-5 h-5 stroke-[2]" />
            </button>

            {/* Left Header Slot: Sidebar button before "Astra" in welcome; docked 3D Astra in active chat which vanishes cleanly on hover to reveal Sidebar button */}
            <div ref={dockSlotRef} className="relative flex items-center justify-center shrink-0">
              {isWelcomeState && !isTyping && dockPhase === "welcome" ? (
                <button
                  type="button"
                  onClick={superAgent.toggleHistoryOpen}
                  className={cn(
                    "w-8 h-8 rounded-lg flex items-center justify-center transition-colors cursor-pointer shrink-0",
                    superAgent.isHistoryOpen
                      ? isDark
                        ? "bg-white/12 text-white"
                        : "bg-slate-100 text-[#1a73e8]"
                      : isDark
                        ? "text-[#94A3B8] hover:text-white hover:bg-white/8"
                        : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-100"
                  )}
                  title="Past conversations"
                  aria-label="Conversation History"
                >
                  <PanelLeft className="w-4 h-4" />
                </button>
              ) : (
                <div className="relative w-[42px] h-[42px] group/dock flex items-center justify-center shrink-0">
                  {/* Docked Character (stays hidden while hero flies in, fades in cleanly on arrival, vanishes on hover) */}
                  <div
                    className={cn(
                      "transition-all duration-300 flex items-center justify-center",
                      !showDockedChar
                        ? "opacity-0 scale-50 pointer-events-none"
                        : "opacity-100 scale-100 group-hover/dock:opacity-0 group-hover/dock:scale-75 group-hover/dock:pointer-events-none"
                    )}
                  >
                    <AstraCharacter
                      mood={voiceStageOpen || isListening ? "listening" : isTyping ? "thinking" : "idle"}
                      size="sm"
                      interactive={false}
                    />
                  </div>
                  {/* Sidebar Toggle Button (clean swap when docked character vanishes on hover) */}
                  <button
                    type="button"
                    onClick={superAgent.toggleHistoryOpen}
                    className={cn(
                      "absolute inset-0 m-auto w-8 h-8 rounded-lg flex items-center justify-center transition-all duration-200 cursor-pointer",
                      "opacity-0 scale-75 group-hover/dock:opacity-100 group-hover/dock:scale-100 focus-visible:opacity-100 focus-visible:scale-100",
                      superAgent.isHistoryOpen
                        ? isDark
                          ? "bg-white/12 text-white"
                          : "bg-slate-100 text-[#1a73e8]"
                        : isDark
                          ? "text-[#94A3B8] hover:text-white hover:bg-white/8"
                          : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-100"
                    )}
                    title="Past conversations"
                    aria-label="Conversation History"
                  >
                    <PanelLeft className="w-4 h-4" />
                  </button>
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 pl-0.5">
              <AstraWordmark
                variant={isDark ? "dark" : "light"}
                className="text-[14px]"
              />
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" title="Online" />
            </div>
          </div>

          {/* Right: Borderless Ghost Controls (New Chat, Fullscreen) */}
          <div className="flex items-center gap-1 shrink-0">
            {/* Quick Toggle to Active Item Drawer */}
            {activeDrawerInfo && (
              <button
                type="button"
                onClick={onClose}
                className={cn(
                  "hidden sm:inline-flex items-center gap-1 px-2 py-1 text-[11.5px] font-medium rounded-lg transition-colors cursor-pointer shrink-0",
                  isDark
                    ? "text-[#60a5fa] hover:bg-white/8"
                    : "text-[#1557b0] hover:bg-slate-100"
                )}
                title={`Back to ${activeDrawerInfo.kind} ${activeDrawerInfo.title}`}
              >
                <ArrowLeft className="w-3.5 h-3.5" />
              </button>
            )}

            {/* New Chat Button */}
            <button
              type="button"
              onClick={superAgent.startNewChat}
              className={cn(
                "w-8 h-8 rounded-lg flex items-center justify-center transition-colors cursor-pointer shrink-0",
                isDark
                  ? "text-[#CBD5E1] hover:text-white hover:bg-white/8"
                  : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-100"
              )}
              title="New Chat"
              aria-label="New Chat"
            >
              <Plus className="w-4 h-4" />
            </button>

            {/* Fullscreen / Restore Toggle Button (opens past conversations sidebar by default when entering fullscreen) */}
            <button
              type="button"
              onClick={() => {
                const next = !isFullScreen;
                setIsFullScreen(next);
                if (next) {
                  superAgent.setIsHistoryOpen(true);
                }
              }}
              className={cn(
                "hidden md:flex w-8 h-8 rounded-lg items-center justify-center transition-colors cursor-pointer shrink-0",
                isDark
                  ? "text-[#94A3B8] hover:text-white hover:bg-white/8"
                  : "text-[#475569] hover:text-[#0F172A] hover:bg-slate-100"
              )}
              title={isFullScreen ? "Shrink to side panel" : "Full Screen"}
              aria-label={isFullScreen ? "Shrink to side panel" : "Full Screen"}
            >
              {isFullScreen ? (
                <Minimize2 className="w-4 h-4" />
              ) : (
                <Maximize2 className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        {/* Main Body with Collapsible History Drawer */}
        <div className="flex-1 flex min-h-0 overflow-hidden relative">
          {/* History Drawer Sidebar */}
          {superAgent.isHistoryOpen && (
            <div
              className={cn(
                "w-[230px] border-r flex flex-col shrink-0 animate-in slide-in-from-left-4 duration-150 z-20 transition-colors",
                isDark ? "border-[#1E2328] bg-[#0A0C0E]" : "border-[#E8E8E5] bg-[#FBFBFA]"
              )}
            >
              <div
                className={cn(
                  "p-3 border-b flex items-center justify-between",
                  isDark ? "border-[#1E2328]" : "border-[#E8E8E5]"
                )}
              >
                <span
                  className={cn(
                    "text-[11px] font-semibold uppercase font-mono tracking-wider",
                    isDark ? "text-[#CBD5E1]" : "text-[#444444]"
                  )}
                >
                  Chats ({superAgent.conversations.length})
                </span>
                <button
                  type="button"
                  onClick={superAgent.startNewChat}
                  className={cn(
                    "px-2 py-1 rounded-[6px] text-[11px] font-medium flex items-center gap-1 cursor-pointer transition-colors",
                    isDark
                      ? "bg-[#1E2328] hover:bg-[#28323B] text-white"
                      : "bg-[#FFFFFF] hover:bg-[#F0F0EE] border border-[#E8E8E5] text-[#0A0A0A]"
                  )}
                  title="Start a new conversation"
                >
                  <Plus className="w-3 h-3 text-[#1a73e8]" />
                  <span>New</span>
                </button>
              </div>

              <div className="flex-1 overflow-y-auto p-2 space-y-3">
                {superAgent.conversations.length === 0 ? (
                  <div className={cn("p-3 text-center text-[11.5px]", isDark ? "text-[#64748B]" : "text-[#888888]")}>
                    No saved chats yet.
                  </div>
                ) : (
                  ["Today", "Yesterday", "Earlier"].map((bucket) => {
                    const bucketConvs = superAgent.conversations.filter(
                      (conv_it) => conv_it.time_bucket === bucket
                    );
                    if (bucketConvs.length === 0) return null;

                    return (
                      <div key={bucket} className="space-y-1">
                        <div className={cn("px-2 py-1 text-[10px] font-mono uppercase", isDark ? "text-[#64748B]" : "text-[#888888]")}>
                          {bucket}
                        </div>
                        {bucketConvs.map((conv) => {
                          const isActive = conv.id === superAgent.currentConversationId;
                          return (
                            <div
                              key={conv.id}
                              onClick={() => superAgent.selectConversation(conv.id)}
                              className={cn(
                                "group p-2 rounded-[8px] transition-all cursor-pointer flex items-center justify-between gap-1.5 text-left",
                                isActive
                                  ? isDark
                                    ? "bg-[#192028] text-white"
                                    : "bg-[#EFF6FF] text-[#0F172A]"
                                  : isDark
                                    ? "hover:bg-[#13161A] text-[#94A3B8] hover:text-[#E2E8F0]"
                                    : "hover:bg-[#F0F0EE] text-[#444444] hover:text-[#0A0A0A]"
                              )}
                            >
                              <div className="min-w-0 flex-1">
                                <div className="text-[12px] font-medium truncate">
                                  {conv.title}
                                </div>
                                <div className={cn("text-[10.5px] truncate", isDark ? "text-[#64748B]" : "text-[#6B7280]")}>
                                  {conv.snippet}
                                </div>
                              </div>
                              <div className="opacity-0 group-hover:opacity-100 flex items-center gap-1 shrink-0">
                                <button
                                  type="button"
                                  title={conv.pinned ? "Unpin" : "Pin"}
                                  onClick={async (e) => {
                                    e.stopPropagation();
                                    await updateAgentConversation(conv.id, { pinned: !conv.pinned });
                                    superAgent.refreshConversations();
                                  }}
                                  className={cn("p-1 transition-colors", isDark ? "hover:text-white" : "hover:text-[#0A0A0A]")}
                                >
                                  <Pin className={cn("w-3 h-3", conv.pinned ? "text-[#1a73e8] fill-[#1a73e8]" : isDark ? "text-[#64748B]" : "text-[#9CA3AF]")} />
                                </button>
                                <button
                                  type="button"
                                  title="Hide thread"
                                  onClick={async (e) => {
                                    e.stopPropagation();
                                    await updateAgentConversation(conv.id, { hidden: true });
                                    if (conv.id === superAgent.currentConversationId) {
                                      superAgent.startNewChat();
                                    }
                                    superAgent.refreshConversations();
                                  }}
                                  className="p-1 hover:text-rose-500 transition-colors"
                                >
                                  <Trash2 className={cn("w-3 h-3", isDark ? "text-[#64748B]" : "text-[#9CA3AF]")} />
                                </button>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    );
                  })
                )}
              </div>
            </div>
          )}

          {/* Center Column: Messages & Input */}
          <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
            {activeDrawerInfo && (
              <div
                className={cn(
                  "px-4 py-1.5 border-b flex items-center justify-between gap-2 text-[11.5px] shrink-0",
                  isDark
                    ? "bg-[#14181B] border-[#1E2328] text-[#CBD5E1]"
                    : "bg-[#EFF6FF]/85 border-[#DBEAFE] text-[#1E3A8A]"
                )}
              >
                <div className="flex items-center gap-1.5 min-w-0">
                  <span className="font-semibold shrink-0">{activeDrawerInfo.kind}:</span>
                  <span className="truncate font-medium">{activeDrawerInfo.title}</span>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    superAgent.setActiveDrawerInfo(null);
                    superAgent.setActivePageItem(null);
                    superAgent.setSelectedContext(propContext || "The whole page");
                  }}
                  className="text-[10.5px] opacity-75 hover:opacity-100 px-1.5 py-0.5 rounded cursor-pointer shrink-0"
                  title="Clear item focus and ask about the whole page"
                >
                  Clear ×
                </button>
              </div>
            )}
            {/* 2. Scrollable Message Thread & Centered Welcome Stage */}
            <div
              className={cn(
                "relative flex-1 overflow-y-auto overflow-x-hidden px-4 sm:px-5 py-4 text-[14px] leading-[1.65] min-w-0 w-full transition-colors flex flex-col",
                isDark ? "bg-[#0E1113]" : "bg-[#FFFFFF]",
                "max-md:bg-transparent max-md:p-3 max-md:pt-4"
              )}
            >
              {/* Centered Welcome Stage (when lifting starts, the GPU FLIP layer takes over seamlessly) */}
              {isWelcomeState && !isTyping && (
                <div className="my-auto max-w-[440px] mx-auto w-full flex flex-col items-center text-center py-4">
                  <div ref={heroCharRef} className="inline-flex items-center justify-center">
                    <AstraCharacter
                      mood={voiceStageOpen || isListening ? "listening" : "idle"}
                      size="lg"
                    />
                  </div>
                  <h2
                    className={cn(
                      "mt-3 text-[21px] font-semibold tracking-[-0.02em] leading-snug balance",
                      isDark ? "text-[#F8FAFC]" : "text-[#0F172A]"
                    )}
                  >
                    {language === "nl"
                      ? `Hoi ${firstUserName}, waar zullen we mee beginnen?`
                      : `Hey ${firstUserName}, what should we tackle?`}
                  </h2>

                  {suggestedChips.length > 0 && (
                    <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
                      {suggestedChips.slice(0, 3).map((chip: string, idx: number) => (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => handleSendQuery(chip)}
                          className={cn(
                            "px-3.5 py-1.5 rounded-full text-[12.5px] font-medium transition-colors cursor-pointer",
                            isDark
                              ? "bg-[#161C22] hover:bg-[#1E2630] text-[#CBD5E1] hover:text-white"
                              : "bg-[#F3F5F8] hover:bg-[#E8EEF6] text-[#334155] hover:text-[#0F172A]"
                          )}
                        >
                          {chip}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Active Chat Thread */}
              {(!isWelcomeState || isTyping) && (
                <div
                  className={cn(
                    "max-w-[760px] mx-auto w-full space-y-5 transition-opacity duration-500",
                    dockPhase === "lifting" ? "opacity-95" : "opacity-100"
                  )}
                >
                  {showCompanionStage && (
                    <div
                      className={cn(
                        "relative flex flex-col items-center py-2 border-b",
                        isDark ? "border-[#1C2229]" : "border-[#EFEFF1]"
                      )}
                    >
                      <button
                        type="button"
                        onClick={() => setShowCompanionStage(false)}
                        className={cn(
                          "absolute right-1 top-1 p-1 rounded-md text-xs cursor-pointer",
                          isDark ? "text-[#64748B] hover:text-white" : "text-[#94A3B8] hover:text-[#0F172A]"
                        )}
                        title="Hide 3D companion stage"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                      <AstraCharacter
                        mood={isListening ? "listening" : isTyping ? "thinking" : "idle"}
                        size="lg"
                      />
                    </div>
                  )}

                  {messages
                    .filter((m) => m.id !== "initial-msg")
                    .map((msg) => (
                      <div
                        key={msg.id}
                        className={cn(
                          "group/msg flex flex-col gap-1.5 min-w-0",
                          msg.sender === "user"
                            ? "ml-auto items-end max-w-[85%] sm:max-w-[76%]"
                            : "mr-auto items-start w-full max-w-full"
                        )}
                      >
                        {msg.sender === "user" ? (
                          /* User Chat Bubble: Soft borderless surface + optional profile avatar from Settings */
                          <div className="flex items-end gap-2">
                            <div
                              className={cn(
                                "px-4 py-2.5 rounded-2xl rounded-br-md text-[13.5px] leading-relaxed break-words [overflow-wrap:anywhere]",
                                isDark
                                  ? "bg-[#1E252D] text-[#F8FAFC]"
                                  : "bg-[#F1F5F9] text-[#0F172A]",
                                "max-md:bg-cyan-500/20 max-md:text-white max-md:backdrop-blur-md"
                              )}
                            >
                              <p className="whitespace-pre-line leading-relaxed">{msg.text}</p>
                            </div>
                            {userAvatarUrl && (
                              <div className="w-7 h-7 rounded-full overflow-hidden shrink-0 border border-slate-200 dark:border-slate-700">
                                {/* eslint-disable-next-line @next/next/no-img-element */}
                                <img
                                  src={userAvatarUrl}
                                  alt={effectiveUserName}
                                  className="w-full h-full object-cover"
                                />
                              </div>
                            )}
                          </div>
                        ) : (
                          /* Assistant Message: Astra mascot icon + unboxed typographic canvas */
                          <div className="w-full flex items-start gap-2.5 min-w-0">
                            <div
                              className={cn(
                                "w-7 h-7 rounded-full overflow-hidden shrink-0 mt-0.5 flex items-center justify-center",
                                isDark ? "bg-[#161C22]" : "bg-[#FFF7ED]"
                              )}
                            >
                              <Image
                                src="/astra-head.png"
                                alt="Astra"
                                width={24}
                                height={24}
                                className="w-6 h-6 object-contain"
                              />
                            </div>
                            <div className="flex-1 space-y-3 min-w-0 text-[14px] leading-[1.65]">
                              {renderMessageSteps(msg, isDark)}

                            <div
                              className={cn(
                                "whitespace-pre-line leading-[1.65] break-words [overflow-wrap:anywhere] min-w-0 max-w-full",
                                isDark ? "text-[#E5E7EB]" : "text-[#0F172A]",
                                "max-md:text-white/95"
                              )}
                              dangerouslySetInnerHTML={{
                                __html: formatMarkdown(msg.text, isDark),
                              }}
                            />

                            {language === "nl" && msg.text.trim() && (
                              <TranslationToggle text={msg.text} language="en" />
                            )}

                            {msg.readSource && (
                              <div
                                className={cn(
                                  "pt-1.5 text-[11.5px] flex items-center gap-1.5",
                                  isDark ? "text-[#64748B]" : "text-[#64748B]"
                                )}
                              >
                                <span className="font-medium">Source:</span>
                                <span className="truncate">{msg.readSource}</span>
                              </div>
                            )}

                            {msg.facts && msg.facts.length > 0 && (
                              <div
                                className={cn(
                                  "pt-2 border-t grid grid-cols-2 gap-x-4 gap-y-2 text-[12px]",
                                  isDark ? "border-[#1E2328]" : "border-[#ECECEF]"
                                )}
                              >
                                {msg.facts.map((fact, idx) => (
                                  <div key={idx} className="flex flex-col">
                                    <span
                                      className={cn(
                                        "text-[11px] mb-0.5",
                                        isDark ? "text-[#64748B]" : "text-[#64748B]"
                                      )}
                                    >
                                      {fact.label}
                                    </span>
                                    <span
                                      className={cn(
                                        "font-semibold truncate",
                                        fact.isAlert ? "text-[#1a73e8]" : isDark ? "text-[#E2E8F0]" : "text-[#0F172A]"
                                      )}
                                    >
                                      {fact.value}
                                    </span>
                                  </div>
                                ))}
                              </div>
                            )}

                            {renderPreviewCardsBlock(msg, isDark, false)}
                            </div>
                          </div>
                        )}

                        {renderMessageActions(msg, isDark, false)}

                        {msg.debugInfo && process.env.NEXT_PUBLIC_SHOW_AGENT_DEBUG === "1" && (
                          <div className={cn("flex items-center gap-1.5 px-1 text-[9.5px] font-mono", isDark ? "text-[#64748B]" : "text-[#888888]")}>
                            <span>stage: {msg.debugInfo.pipeline_stage}</span>
                            {msg.debugInfo.fallback_reason && (
                              <span className="text-amber-600 font-semibold">
                                · {msg.debugInfo.fallback_reason}
                              </span>
                            )}
                          </div>
                        )}

                        <span
                          className={cn(
                            "text-[10.5px] px-1 opacity-0 group-hover/msg:opacity-100 transition-opacity select-none",
                            isDark ? "text-[#64748B]" : "text-[#94A3B8]"
                          )}
                        >
                          {msg.timestamp}
                        </span>
                      </div>
                    ))}

                  {isTyping && renderLiveThinking()}

                  <div ref={messagesEndRef} />
                </div>
              )}
            </div>

            {/* 4. Clean Composer with Inline Reactive Voice Waveform */}
            <div
              className={cn(
                "px-4 sm:px-5 pt-1 flex-shrink-0 transition-colors bg-transparent",
                isFullScreen ? "pb-7 sm:pb-8" : "pb-5",
                "max-md:px-3 max-md:pb-[calc(1rem+env(safe-area-inset-bottom,0px))]"
              )}
            >
              <div className="max-w-[760px] mx-auto w-full space-y-2">
                {/* Follow-up Suggestion Chips (only after first real turn so Welcome Stage never duplicates them) */}
                {!isWelcomeState && suggestedChips.length > 0 && !isTyping && (
                  <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5 scrollbar-none no-scrollbar">
                    {suggestedChips.slice(0, 3).map((chip: string, idx: number) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => handleSendQuery(chip)}
                        className={cn(
                          "px-3 py-1 rounded-full text-[12px] font-medium transition-colors whitespace-nowrap cursor-pointer shrink-0",
                          isDark
                            ? "bg-[#161C22] hover:bg-[#1E2630] text-[#94A3B8] hover:text-white"
                            : "bg-[#F3F5F8] hover:bg-[#E8EEF6] text-[#475569] hover:text-[#0F172A]"
                        )}
                      >
                        {chip}
                      </button>
                    ))}
                  </div>
                )}

                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (voiceStageOpen || isListening) {
                      stopListening();
                      setVoiceStageOpen(false);
                    }
                    handleSendQuery(inputQuery);
                  }}
                  className={composerFormClassName}
                >
                  <textarea
                    ref={inputRef}
                    rows={1}
                    disabled={isTyping}
                    value={inputQuery}
                    onChange={(e) => {
                      setInputQuery(e.target.value);
                    }}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && !e.shiftKey) {
                        e.preventDefault();
                        if (isVoiceActive) {
                          stopListening();
                          setVoiceStageOpen(false);
                        }
                        handleSendQuery(inputQuery);
                      }
                    }}
                    placeholder={
                      isVoiceActive
                        ? language === "nl"
                          ? "Spreek nu — tekst verschijnt hier..."
                          : "Listening — speak cleanly into your mic..."
                        : t("agent.ask_placeholder")
                    }
                    className={cn("text-[13.5px]", composerTextareaClassName)}
                  />

                  {renderComposerActionRow(true)}
                </form>
                {renderAiDisclaimer()}
              </div>
            </div>
          </div>
        </div>
      </aside>
      <SendConfirmModal
        isOpen={pendingDraftConfirm !== null}
        channel={pendingDraftConfirm?.channel ?? "whatsapp"}
        recipient={pendingDraftConfirm?.recipient}
        editableRecipient={pendingDraftConfirm?.recipientsEditable !== false}
        initialCc={pendingDraftConfirm?.initialCc}
        initialBcc={pendingDraftConfirm?.initialBcc}
        replyAllCc={pendingDraftConfirm?.replyAllCc}
        editableSubject={Boolean(
          pendingDraftConfirm?.recipientsEditable !== false &&
            !(pendingDraftConfirm?.subject || "").toLowerCase().startsWith("re:")
        )}
        subject={pendingDraftConfirm?.subject}
        body={pendingDraftConfirm?.body ?? ""}
        isSending={sendingCardId !== null && sendingCardId === pendingDraftConfirm?.cardStateKey}
        onConfirm={async (recipients) => {
          if (!pendingDraftConfirm) return;
          const target = pendingDraftConfirm;
          setPendingDraftConfirm(null);
          await handleApproveDraft(target.cardStateKey, target.actionId, target.caseId, target.choiceKey, target.body, "send", recipients);
        }}
        onSaveDraft={async (recipients) => {
          if (!pendingDraftConfirm) return;
          const target = pendingDraftConfirm;
          setPendingDraftConfirm(null);
          await handleApproveDraft(target.cardStateKey, target.actionId, target.caseId, target.choiceKey, target.body, "draft", recipients);
        }}
        onCancel={() => setPendingDraftConfirm(null)}
      />
    </>
  );
}



// Clean developer debugging, audit logs, and raw message dumps from card text
function cleanCardBody(body?: string | null): string {
  if (!body) return "";
  let clean = body;
  // 1. Strip developer audit logs like [Action Taken: ...]
  clean = clean.replace(/\[Action Taken:[\s\S]*?\]/gi, "");
  // 2. Strip recent messages trailer like | Recent messages: ...
  if (clean.includes(" | Recent messages:")) {
    clean = clean.split(" | Recent messages:")[0];
  }
  // 3. Strip any inline [dd Mmm hh:mm Inbound/Outbound...]: "..."
  clean = clean.replace(/\[\d{1,2}\s+[A-Za-z]{3}\s+\d{1,2}:\d{2}\s+(Inbound|Outbound)[^\]]*\]:?\s*(\"[^\"]*\"|'[^']*'|[^;\]]*)/gi, "");
  // 4. Strip tool chatter prefixes
  clean = clean.replace(/^(\s*Opening (cases|inbox|maintenance|money|properties|calendar|documents|approvals)\.?)+/gi, "");
  // 5. Strip leftover trailing delimiters like | or ; or quotes
  clean = clean.replace(/[\s|;\"]+$/g, "");
  // 6. Collapse extra whitespace
  clean = clean.replace(/\s+/g, " ").trim();
  return clean;
}

// Resolve contractor name cleanly without inventing entities from keyword guesses
function resolveContractorName(card?: PreviewCardData | null): string | null {
  if (!card) return null;
  const raw = card.contractor?.trim();
  if (raw && raw !== "Assigned Contractor" && raw !== "Contractor" && !raw.startsWith("Assigned")) {
    return raw;
  }
  return null;
}

// Filter execution steps to prevent developer chatter or truncated answers leaking
function filterValidSteps(steps?: string[]): string[] {
  if (!steps || !steps.length) return [];
  return steps.filter((st) => {
    const s = st.trim();
    if (!s) return false;
    if (/embedding|postgres|chunks|dim|rag|memory_items|document_chunks/i.test(s)) return false;
    if (/^(opening|reading|fetching|querying|searching|checking)\b/i.test(s)) return false;
    if (/^first,\s/i.test(s) || /^based on\b/i.test(s) || /^open tasks:/i.test(s)) return false;
    if (s.length > 70) return false;
    return true;
  });
}

const ISO_MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function formatMarkdown(text: string, isDark: boolean = false): string {
  if (!text) return "";
  let clean = text
    // Strip leading tool chatter e.g. "Opening cases.", "Opening inbox."
    .replace(/^(Opening (cases|inbox|maintenance|money|properties|calendar|documents|approvals)\.?\s*)+/gi, "")
    .trim();

  // 0. Escape HTML special characters first so LLM/user content cannot inject raw markup
  clean = clean
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

  // 1a. Clean up inline ISO microsecond/timezone timestamps: 2026-11-11 11:24:03.646025+00:00 -> 11 Nov 2026, 11:24
  clean = clean.replace(
    /\b(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})\b/g,
    (full, _y, m, d, hh, mm) => {
      const mIdx = Number(m) - 1;
      const mon = ISO_MONTH_NAMES[mIdx];
      if (!mon) return full;
      return `${d} ${mon} ${_y}, ${hh}:${mm}`;
    }
  );

  // 1b. Shorten raw database UUIDs to last 6 hex chars (matching backend short_case_ref), preserving URLs
  clean = clean.replace(
    /(?<![/?=&-])\b(?:case\s+)?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{6}([0-9a-f]{6})\b(?![/?=&-])/gi,
    "#$1"
  );

  // 2. Markdown links: [Label](url) -> clean clickable anchor tag (reject quotes/angle brackets in URL)
  clean = clean.replace(
    /\[(.*?)\]\((https?:\/\/[^\s)<>"']+)\)/g,
    '<a href="$2" target="_blank" rel="noopener noreferrer" class="text-amber-600 hover:underline font-medium inline-flex items-center gap-1 break-all">$1 ↗</a>'
  );

  // 3. Ticket references: #b72267 (BEFORE HTML tags with hex classes, skipping entities like &#39;)
  const ticketClass = isDark
    ? "text-sky-300 bg-sky-500/15 border-sky-500/30"
    : "text-sky-800 bg-sky-50 border-sky-200";
  clean = clean.replace(
    /(?<![&a-zA-Z0-9])(#[0-9a-f]{6,8})\b/gi,
    `<span class="font-mono text-[11px] font-semibold ${ticketClass} px-1.5 py-0.5 rounded border inline-block">$1</span>`
  );

  // 4. Currency amounts: €650 or € 650,00 -> monospace tabular-nums pill
  const currClass = isDark
    ? "text-emerald-300 bg-emerald-500/15 border-emerald-500/30"
    : "text-emerald-800 bg-emerald-50 border-emerald-200";
  clean = clean.replace(
    /(€\s?\d+(?:[.,]\d+)*(?:,-)?)/g,
    `<span class="font-mono tabular-nums font-semibold ${currClass} px-1.5 py-0.5 rounded border text-[12px] inline-block">$1</span>`
  );

  // 5. Inline backticks: `code`
  const codeClass = isDark
    ? "bg-[#181D22] text-[#E2E8F0] border-[#262F38]"
    : "bg-[#F3F4F6] text-[#1F2937] border-[#E5E7EB]";
  clean = clean.replace(
    /`([^`]+)`/g,
    `<code class="px-1.5 py-0.5 rounded font-mono text-[12px] break-all border ${codeClass}">$1</code>`
  );

  // 6. Structured Headings: ### Header
  const headingClass = isDark ? "text-[#94A3B8]" : "text-[#374151]";
  clean = clean.replace(
    /^###\s+(.*?)$/gm,
    `<div class="text-[11.5px] font-semibold uppercase tracking-wider ${headingClass} mt-3 mb-1.5 flex items-center gap-1.5"><span class="w-1.5 h-1.5 rounded-full bg-amber-500 shrink-0"></span><span>$1</span></div>`
  );

  // 7. Executive Callout Quotes: Group contiguous escaped blockquote lines (`^&gt;`) into a cohesive card
  const quoteBoxClass = isDark
    ? "border-[#2B3440] text-[#CBD5E1]"
    : "border-[#CBD5E1] text-[#334155]";
  clean = clean.replace(
    /(?:^&gt;[ \t]?[^\n]*(?:\r?\n|$))+/gm,
    (block) => {
      const lines = block
        .trimEnd()
        .split(/\r?\n/)
        .map((l) => l.replace(/^&gt;[ \t]?/, ""))
        .join("\n")
        .trim();
      return `<div class="border-l ${quoteBoxClass} pl-3.5 py-0.5 my-2 text-[13px] leading-relaxed font-normal">\n${lines}\n</div>`;
    }
  );

  // 8. Numbered Step Lists: 1. ... (clean tabular numerals, no badge boxes)
  const numTextClass = isDark ? "text-[#94A3B8]" : "text-[#64748B]";
  clean = clean.replace(
    /^(\d+)\.\s+(.*?)$/gm,
    `<div class="flex items-baseline gap-2 my-1"><span class="tabular-nums ${numTextClass} text-[12.5px] font-semibold shrink-0">$1.</span><span class="break-words min-w-0 flex-1">$2</span></div>`
  );

  // 9. Bullet list: •, -, or single * (before bold/italics so `* **Name**: ...` renders cleanly as a bullet)
  clean = clean.replace(
    /^([•\-]|\*(?!\*))\s+(.*?)$/gm,
    '<div class="flex items-start gap-2 my-1"><span class="text-amber-500 font-bold shrink-0">•</span><span class="break-words min-w-0 flex-1">$2</span></div>'
  );

  // 10. Bold: **text**
  const boldClass = isDark ? "text-[#FFFFFF]" : "text-[#0A0A0A]";
  clean = clean.replace(/\*\*(.*?)\*\*/g, `<strong class="${boldClass} font-semibold">$1</strong>`);

  // 11. Italics: *text*
  const italicClass = isDark ? "text-[#CCCCCC]" : "text-[#4B5563]";
  clean = clean.replace(/\*(.*?)\*/g, `<em class="${italicClass}">$1</em>`);

  return clean;
}
