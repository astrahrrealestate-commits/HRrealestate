"use client";

import React, { createContext, useContext, useState, useEffect, useRef, useCallback } from "react";
import {
  prewarmAgentPage,
  askAgent,
  AssistantCard,
  ConversationSummaryItem,
  getAgentConversations,
  getConversationDetail,
  PreviewCardData,
} from "@/lib/api";
import { formatClock } from "@/lib/clock";
import { createGate } from "@/lib/singleFlight";
import { INITIAL_LIVE_STATUS, reduceLiveStatus, type LiveAgentStatus } from "@/lib/askStatus";
import type { AnswerSource } from "@/lib/sources";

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

export interface ActiveDrawerInfo {
  title: string;
  kind: "Ticket" | "Invoice" | "Thread" | string;
}

export interface ActivePageItem {
  caseId?: string | null;
  threadId?: string | null;
  approvalId?: string | null;
  ticketNumber?: string | null;
}

interface SuperAgentContextType {
  isOpen: boolean;
  setIsOpen: (open: boolean) => void;
  toggleOpen: () => void;
  currentPageName: string;
  setCurrentPageName: (name: string) => void;
  selectedContext: string;
  setSelectedContext: (ctx: string) => void;
  activePageItem: ActivePageItem | null;
  setActivePageItem: (item: ActivePageItem | null) => void;
  panelMode: "center" | "docked";
  setPanelMode: (mode: "center" | "docked") => void;
  togglePanelMode: () => void;
  messages: AssistantMessage[];
  setMessages: React.Dispatch<React.SetStateAction<AssistantMessage[]>>;
  clearMessages: () => void;
  activeDrawerInfo: ActiveDrawerInfo | null;
  setActiveDrawerInfo: (info: ActiveDrawerInfo | null) => void;
  currentConversationId: string | null;
  setCurrentConversationId: (id: string | null) => void;
  conversationTitle: string;
  setConversationTitle: (title: string) => void;
  conversations: ConversationSummaryItem[];
  refreshConversations: () => Promise<void>;
  isHistoryOpen: boolean;
  setIsHistoryOpen: (open: boolean) => void;
  toggleHistoryOpen: () => void;
  startNewChat: () => void;
  selectConversation: (id: string) => Promise<void>;
  isLoadingConversation: boolean;
  isTyping: boolean;
  liveStage: string;
  liveSteps: string[];
  liveStatus: LiveAgentStatus;
  sendQuery: (queryText: string, pageContextLabel: string) => Promise<boolean>;
  dockWidthPx: number;
  setDockWidthPx: (w: number) => void;
  isFullScreen: boolean;
  setIsFullScreen: (fs: boolean) => void;
  bridgePageName?: string;
  bridgeSelectedContext?: string;
  registerPageBridge: (
    pageName?: string,
    selectedContext?: string,
    onAction?: (actionType: string, payload?: unknown) => void
  ) => void;
  clearPageBridge: () => void;
  triggerPageAction: (actionType: string, payload?: unknown) => void;
}

export function contextKeyOf(item: ActivePageItem | null, drawer: ActiveDrawerInfo | null): string | null {
  if (item?.caseId) return `case:${item.caseId}`;
  if (item?.threadId) return `thread:${item.threadId}`;
  if (item?.approvalId) return `approval:${item.approvalId}`;
  if (item?.ticketNumber) return `ticket:${item.ticketNumber}`;
  if (drawer?.title) return `drawer:${drawer.kind}:${drawer.title}`;
  return null;
}

const SuperAgentContext = createContext<SuperAgentContextType | null>(null);

const STORAGE_KEY = "estateos_superagent_open";
const MESSAGES_KEY = "estateos_superagent_messages";
const MODE_KEY = "estateos_superagent_mode";

const DEFAULT_INITIAL_MESSAGE: AssistantMessage = {
  id: "initial-msg",
  sender: "assistant",
  timestamp: "Just now",
  text: `I know your queue, portfolio, and financial logs. Ask me to explain an item, find a document, check tenant arrears, or pick what to do first.`,
  actions: [
    {
      label: "What should I do first?",
      actionType: "query",
      payload: "What should I do first?",
      isPrimary: true,
    },
  ],
};

export function SuperAgentProvider({ children }: { children: React.ReactNode }) {
  const [isOpen, setIsOpenState] = useState<boolean>(false);
  const [panelMode, setPanelModeState] = useState<"center" | "docked">("center");
  const [currentPageName, setCurrentPageName] = useState<string>("Today");
  const [selectedContext, setSelectedContext] = useState<string>("The whole page");
  const [activePageItem, setActivePageItem] = useState<ActivePageItem | null>(null);
  const [messages, setMessages] = useState<AssistantMessage[]>([DEFAULT_INITIAL_MESSAGE]);
  const [activeDrawerInfo, setActiveDrawerInfo] = useState<ActiveDrawerInfo | null>(null);
  const [currentConversationId, setCurrentConversationIdState] = useState<string | null>(null);
  const [conversationTitle, setConversationTitle] = useState<string>("New Chat");
  const [conversations, setConversations] = useState<ConversationSummaryItem[]>([]);
  const [isHistoryOpen, setIsHistoryOpen] = useState<boolean>(false);
  const [isLoadingConversation, setIsLoadingConversation] = useState<boolean>(false);
  const [isTyping, setIsTyping] = useState<boolean>(false);
  const [liveStage, setLiveStage] = useState<string>("thinking");
  const [liveSteps, setLiveSteps] = useState<string[]>([]);
  const [liveStatus, setLiveStatus] = useState<LiveAgentStatus>(INITIAL_LIVE_STATUS);
  const [dockWidthPx, setDockWidthPx] = useState<number>(0);
  const [isFullScreen, setIsFullScreen] = useState<boolean>(false);
  const [bridgePageName, setBridgePageName] = useState<string | undefined>(undefined);
  const [bridgeSelectedContext, setBridgeSelectedContext] = useState<string | undefined>(undefined);
  const bridgeActionRef = useRef<((actionType: string, payload?: unknown) => void) | undefined>(undefined);
  const isInitialized = useRef<boolean>(false);

  const sendGateRef = useRef(createGate());
  const activeAbortRef = useRef<AbortController | null>(null);
  const chatEpochRef = useRef<number>(0);
  const chatContextKeyRef = useRef<string | null>(null);
  const savedChatsRef = useRef<
    Map<string, { conversationId: string | null; title: string; messages: AssistantMessage[] }>
  >(new Map());
  const messagesRef = useRef<AssistantMessage[]>(messages);
  const currentConvIdRef = useRef<string | null>(currentConversationId);
  const conversationTitleRef = useRef<string>(conversationTitle);
  const activePageItemRef = useRef<ActivePageItem | null>(activePageItem);

  messagesRef.current = messages;
  currentConvIdRef.current = currentConversationId;
  conversationTitleRef.current = conversationTitle;
  activePageItemRef.current = activePageItem;

  const setCurrentConversationId = useCallback((id: string | null, ctxKey?: string | null) => {
    setCurrentConversationIdState(id);
    currentConvIdRef.current = id;
    const effectiveCtx = ctxKey !== undefined ? ctxKey : chatContextKeyRef.current;
    if (id) {
      try {
        localStorage.setItem("estateos_superagent_conv_id", id);
        if (effectiveCtx) localStorage.setItem("estateos_superagent_conv_ctx", effectiveCtx);
        else localStorage.removeItem("estateos_superagent_conv_ctx");
      } catch {}
    } else {
      try {
        localStorage.removeItem("estateos_superagent_conv_id");
        localStorage.removeItem("estateos_superagent_conv_ctx");
      } catch {}
    }
  }, []);

  const abortActiveTurn = useCallback(() => {
    chatEpochRef.current += 1;
    if (activeAbortRef.current) {
      activeAbortRef.current.abort();
      activeAbortRef.current = null;
    }
    setIsTyping(false);
    setLiveStage("thinking");
    setLiveSteps([]);
    setLiveStatus(INITIAL_LIVE_STATUS);
    sendGateRef.current.leave();
  }, []);

  const refreshConversations = useCallback(async () => {
    const list = await getAgentConversations();
    setConversations(list);
  }, []);

  const startNewChat = useCallback(() => {
    abortActiveTurn();
    const ctxKey = contextKeyOf(activePageItemRef.current, null);
    if (ctxKey) savedChatsRef.current.delete(ctxKey);
    chatContextKeyRef.current = ctxKey ?? chatContextKeyRef.current;
    setCurrentConversationId(null);
    setConversationTitle("New Chat");
    setMessages([DEFAULT_INITIAL_MESSAGE]);
  }, [abortActiveTurn, setCurrentConversationId]);

  const selectConversation = useCallback(
    async (id: string, ctxKeyOverride?: string | null) => {
      abortActiveTurn();
      const loadEpoch = chatEpochRef.current;
      setIsLoadingConversation(true);
      try {
        const detail = await getConversationDetail(id);
        if (chatEpochRef.current !== loadEpoch) return;
        if (detail) {
          const targetCtx = ctxKeyOverride !== undefined ? ctxKeyOverride : chatContextKeyRef.current;
          setCurrentConversationId(detail.id, targetCtx);
          setConversationTitle(detail.title || "Conversation");
          if (detail.turns && detail.turns.length > 0) {
            const parsedMsgs: AssistantMessage[] = detail.turns.map((t) => ({
              id: t.id,
              sender: t.sender,
              timestamp: t.timestamp || "Just now",
              text: t.text,
              steps: t.steps,
              sources: t.sources,
              previewCard: t.previewCard,
              previewCards:
                t.previewCards && t.previewCards.length > 0
                  ? t.previewCards
                  : t.previewCard
                    ? [t.previewCard]
                    : [],
              cards: t.cards,
              actions: t.actions as any,
              suggestedPrompts: t.suggestedPrompts,
            }));
            setMessages(parsedMsgs);
          } else {
            setMessages([DEFAULT_INITIAL_MESSAGE]);
          }
        } else {
          setCurrentConversationId(null);
        }
      } finally {
        if (chatEpochRef.current === loadEpoch) {
          setIsLoadingConversation(false);
        }
      }
    },
    [abortActiveTurn, setCurrentConversationId]
  );

  // Scope chat per opened thread/ticket/item so an unrelated chat never appears under a new "Thread: ..." header.
  useEffect(() => {
    const nextKey = contextKeyOf(activePageItem, activeDrawerInfo);
    if (nextKey === null || nextKey === chatContextKeyRef.current) return;

    const prevKey = chatContextKeyRef.current;
    const hasConversation =
      currentConvIdRef.current !== null ||
      messagesRef.current.some((m) => m.sender === "user") ||
      isLoadingConversation;

    if (prevKey && hasConversation) {
      savedChatsRef.current.set(prevKey, {
        conversationId: currentConvIdRef.current,
        title: conversationTitleRef.current,
        messages: messagesRef.current,
      });
    }

    if (hasConversation) {
      abortActiveTurn();
      setIsLoadingConversation(false);
      const restored = savedChatsRef.current.get(nextKey);
      chatContextKeyRef.current = nextKey;
      if (restored) {
        setCurrentConversationId(restored.conversationId, nextKey);
        setConversationTitle(restored.title);
        setMessages(restored.messages);
      } else {
        setCurrentConversationId(null, nextKey);
        setConversationTitle("New Chat");
        setMessages([DEFAULT_INITIAL_MESSAGE]);
      }
    } else {
      chatContextKeyRef.current = nextKey;
    }
  }, [activePageItem, activeDrawerInfo, isLoadingConversation, abortActiveTurn, setCurrentConversationId]);

  const sendQuery = useCallback(
    async (queryText: string, pageContextLabel: string): Promise<boolean> => {
      const trimmed = queryText.trim();
      if (!trimmed) return false;
      if (!sendGateRef.current.enter()) return false;

      const epoch = chatEpochRef.current;
      const controller = new AbortController();
      activeAbortRef.current = controller;

      const userMsg: AssistantMessage = {
        id: `user-${Date.now()}`,
        sender: "user",
        timestamp: formatClock(new Date()),
        text: trimmed,
      };

      const updatedMessages = [...messagesRef.current, userMsg];
      setMessages(updatedMessages);
      setLiveStage("thinking");
      setLiveSteps([]);
      setLiveStatus({ label: "Analyzing request...", etaSeconds: null, updatedAtMs: null });
      setIsTyping(true);

      const recentHistory = messagesRef.current
        .slice(-6)
        .map((m) => `${m.sender === "user" ? "Owner" : "Agent"}: ${m.text}`);

      try {
        const res = await askAgent(
          trimmed,
          pageContextLabel,
          recentHistory,
          currentConvIdRef.current,
          (status) => {
            if (controller.signal.aborted || chatEpochRef.current !== epoch) return;
            if (status.stage && status.stage !== "step" && status.stage !== "heartbeat") {
              setLiveStage(status.stage);
            }
            setLiveStatus((prev) => reduceLiveStatus(prev, status));
            if (status.step) {
              setLiveSteps((prev) => (prev.includes(status.step!) ? prev : [...prev, status.step!]));
            }
          },
          activePageItemRef.current,
          controller.signal
        );

        if (controller.signal.aborted || chatEpochRef.current !== epoch) {
          return true;
        }

        if (res.conversation_id) {
          setCurrentConversationId(res.conversation_id);
        }
        if (res.conversation_title) {
          setConversationTitle(res.conversation_title);
        }
        void refreshConversations();
        if (
          typeof window !== "undefined" &&
          Array.isArray(res.previewCards) &&
          res.previewCards.some((c) => c.type === "draft_message")
        ) {
          window.dispatchEvent(
            new CustomEvent("estateos:draft-updated", { detail: { caseId: res.previewCards[0]?.caseId } })
          );
        }

        const parsedActions: AssistantAction[] = [];
        if (res.actions && res.actions.length > 0) {
          parsedActions.push(...res.actions);
        } else if (res.suggestedAction) {
          const fallbackTarget =
            res.previewCard?.targetUrl ||
            (res.previewCard?.caseId ? `/maintenance?ticket=${res.previewCard.caseId}` : "/maintenance");
          parsedActions.push({
            label: res.suggestedAction,
            actionType: "navigate",
            payload: fallbackTarget,
            isPrimary: true,
          });
        }

        const botMsg: AssistantMessage = {
          id: `agent-${Date.now()}`,
          sender: "assistant",
          timestamp: formatClock(new Date()),
          text: res.answer,
          steps: res.steps,
          sources: res.sources,
          previewCard: res.previewCard,
          previewCards: res.previewCards || (res.previewCard ? [res.previewCard] : []),
          cards: res.cards,
          debugInfo: res.debugInfo,
          actions: parsedActions.length > 0 ? parsedActions : undefined,
          suggestedPrompts: res.suggestedPrompts,
        };
        setMessages((prev) => [...prev, botMsg]);
      } catch (err) {
        if (controller.signal.aborted || chatEpochRef.current !== epoch) {
          return true;
        }
        console.error("Super Agent query failed:", err);
        const errorMsg: AssistantMessage = {
          id: `err-${Date.now()}`,
          sender: "assistant",
          timestamp: formatClock(new Date()),
          text: "I was unable to complete your request right now. Please verify the backend connection and try again.",
        };
        setMessages((prev) => [...prev, errorMsg]);
      } finally {
        if (activeAbortRef.current === controller) {
          activeAbortRef.current = null;
          setIsTyping(false);
          setLiveStatus(INITIAL_LIVE_STATUS);
          sendGateRef.current.leave();
        }
      }
      return true;
    },
    [refreshConversations, setCurrentConversationId]
  );

  const toggleHistoryOpen = () => {
    setIsHistoryOpen((prev) => !prev);
  };

  // Load persistent open state, mode & messages across page navigations
  useEffect(() => {
    try {
      const stored = localStorage.getItem(STORAGE_KEY);
      if (stored === "true") {
        setIsOpenState(true);
      }
      const storedMode = localStorage.getItem(MODE_KEY);
      if (storedMode === "docked" || storedMode === "center") {
        setPanelModeState(storedMode);
      } else {
        setPanelModeState("center");
      }
      const savedConvId = localStorage.getItem("estateos_superagent_conv_id");
      const savedConvCtx = localStorage.getItem("estateos_superagent_conv_ctx");
      const currentKey = contextKeyOf(activePageItemRef.current, null);
      if (savedConvId && (!currentKey || savedConvCtx === currentKey)) {
        chatContextKeyRef.current = savedConvCtx;
        selectConversation(savedConvId, savedConvCtx);
      }
      refreshConversations();
    } catch {} finally {
      isInitialized.current = true;
    }
  }, []);

// SessionStorage replaced by Postgres turn persistence

  // Debounced background pre-warming of open page facts (Task 4)
  useEffect(() => {
    const timer = setTimeout(() => {
      prewarmAgentPage({
        pageName: currentPageName,
        caseId: activePageItem?.caseId || undefined,
        threadId: activePageItem?.threadId || undefined,
        approvalId: activePageItem?.approvalId || undefined,
        ticketNumber: activePageItem?.ticketNumber || undefined,
      });
    }, 350);
    return () => clearTimeout(timer);
  }, [currentPageName, activePageItem]);

  const setIsOpen = (open: boolean) => {
    setIsOpenState(open);
    try {
      localStorage.setItem(STORAGE_KEY, open ? "true" : "false");
    } catch {}
  };

  const toggleOpen = () => {
    setIsOpen(!isOpen);
  };

  const setPanelMode = (mode: "center" | "docked") => {
    setPanelModeState(mode);
    try {
      localStorage.setItem(MODE_KEY, mode);
    } catch {}
  };

  const togglePanelMode = () => {
    const nextMode = panelMode === "center" ? "docked" : "center";
    setPanelMode(nextMode);
  };

  const clearMessages = () => {
    setMessages([DEFAULT_INITIAL_MESSAGE]);
    try {
      sessionStorage.removeItem(MESSAGES_KEY);
    } catch {}
  };

  const registerPageBridge = useCallback(
    (
      pageName?: string,
      ctxText?: string,
      onAction?: (actionType: string, payload?: unknown) => void
    ) => {
      setBridgePageName(pageName);
      setBridgeSelectedContext(ctxText);
      bridgeActionRef.current = onAction;
    },
    []
  );

  const clearPageBridge = useCallback(() => {
    setBridgePageName(undefined);
    setBridgeSelectedContext(undefined);
    bridgeActionRef.current = undefined;
  }, []);

  const triggerPageAction = useCallback((actionType: string, payload?: unknown) => {
    bridgeActionRef.current?.(actionType, payload);
  }, []);

  return (
    <SuperAgentContext.Provider
      value={{
        isOpen,
        setIsOpen,
        toggleOpen,
        panelMode,
        setPanelMode,
        togglePanelMode,
        currentPageName,
        setCurrentPageName,
        selectedContext,
        setSelectedContext,
        activePageItem,
        setActivePageItem,
        messages,
        setMessages,
        clearMessages,
        activeDrawerInfo,
        setActiveDrawerInfo,
        currentConversationId,
        setCurrentConversationId,
        conversationTitle,
        setConversationTitle,
        conversations,
        refreshConversations,
        isHistoryOpen,
        setIsHistoryOpen,
        toggleHistoryOpen,
        startNewChat,
        selectConversation,
        isLoadingConversation,
        isTyping,
        liveStage,
        liveSteps,
        liveStatus,
        sendQuery,
        dockWidthPx,
        setDockWidthPx,
        isFullScreen,
        setIsFullScreen,
        bridgePageName,
        bridgeSelectedContext,
        registerPageBridge,
        clearPageBridge,
        triggerPageAction,
      }}
    >
      {children}
    </SuperAgentContext.Provider>
  );
}

export function useSuperAgent() {
  const context = useContext(SuperAgentContext);
  if (!context) {
    // Graceful fallback if used outside provider
    return {
      isOpen: false,
      setIsOpen: () => {},
      toggleOpen: () => {},
      panelMode: "center" as const,
      setPanelMode: () => {},
      togglePanelMode: () => {},
      currentPageName: "Today",
      setCurrentPageName: () => {},
      selectedContext: "The whole page",
      setSelectedContext: () => {},
      activePageItem: null,
      setActivePageItem: () => {},
      messages: [],
      setMessages: () => {},
      clearMessages: () => {},
      activeDrawerInfo: null,
      setActiveDrawerInfo: () => {},
      currentConversationId: null,
      setCurrentConversationId: () => {},
      conversationTitle: "New Chat",
      setConversationTitle: () => {},
      conversations: [],
      refreshConversations: async () => {},
      isHistoryOpen: false,
      setIsHistoryOpen: () => {},
      toggleHistoryOpen: () => {},
      startNewChat: () => {},
      selectConversation: async () => {},
      isLoadingConversation: false,
      isTyping: false,
      liveStage: "thinking",
      liveSteps: [],
      liveStatus: INITIAL_LIVE_STATUS,
      sendQuery: async () => false,
      dockWidthPx: 0,
      setDockWidthPx: () => {},
      isFullScreen: false,
      setIsFullScreen: () => {},
      bridgePageName: undefined,
      bridgeSelectedContext: undefined,
      registerPageBridge: () => {},
      clearPageBridge: () => {},
      triggerPageAction: () => {},
    };
  }
  return context;
}
