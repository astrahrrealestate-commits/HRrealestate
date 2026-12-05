"use client";

import React, { useEffect } from "react";
import { useSuperAgent } from "@/context/SuperAgentContext";

export interface AstraDockSlotProps {
  currentPageName?: string;
  selectedContext?: string;
  onActionTriggered?: (actionType: string, payload?: unknown) => void;
}

/**
 * Lightweight per-page placeholder that registers the active page's Astra context
 * and reserves horizontal width on desktop beside the persistent shell-mounted
 * `AskEstateOSPanel`, avoiding full Astra remounts on route changes.
 */
export function AstraDockSlot({
  currentPageName,
  selectedContext,
  onActionTriggered,
}: AstraDockSlotProps) {
  const {
    isOpen,
    isFullScreen,
    dockWidthPx,
    registerPageBridge,
    clearPageBridge,
  } = useSuperAgent();

  useEffect(() => {
    registerPageBridge(currentPageName, selectedContext, onActionTriggered);
  }, [currentPageName, selectedContext, onActionTriggered, registerPageBridge]);

  useEffect(() => {
    return () => {
      clearPageBridge();
    };
  }, [clearPageBridge]);

  const reservedWidth = isOpen && !isFullScreen ? dockWidthPx : 0;

  return (
    <div
      aria-hidden="true"
      className="hidden md:block shrink-0"
      style={{ width: reservedWidth }}
    />
  );
}
