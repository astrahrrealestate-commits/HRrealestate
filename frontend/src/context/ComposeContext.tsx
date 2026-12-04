"use client";

import React, { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import { Check } from "lucide-react";
import { ComposeWindow } from "@/components/compose/ComposeWindow";
import { useAuth } from "@/context/AuthContext";
import { useContactSuggestions } from "@/hooks/useContactSuggestions";
import { addWindow, type ComposeInitial, type ComposeWindowState } from "@/lib/composeWindows";

interface ComposeApi {
  /** Opens a compose window (empty, prefilled, or an existing EstateOS draft by `draftId`). */
  openCompose: (initial?: ComposeInitial) => void;
}

const ComposeContext = createContext<ComposeApi | null>(null);
const NO_PROVIDER: ComposeApi = { openCompose: () => {} };

/** Compose windows live above the pages, so a half-written email stays open while he moves around EstateOS. */
export function ComposeProvider({ children }: { children: React.ReactNode }) {
  const { canAccess } = useAuth();
  const allowed = canAccess("inbox");
  const [windows, setWindows] = useState<ComposeWindowState[]>([]);
  const [toast, setToast] = useState<string | null>(null);
  const counter = useRef(0);
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const suggest = useContactSuggestions(allowed && windows.length > 0);

  const openCompose = useCallback(
    (initial: ComposeInitial = {}) => {
      if (!allowed) return;
      counter.current += 1;
      setWindows((prev) => addWindow(prev, { id: `compose-${counter.current}`, mode: "normal", initial }));
    },
    [allowed]
  );
  const setMode = (id: string, mode: ComposeWindowState["mode"]) =>
    setWindows((prev) =>
      prev.map((w) => (w.id === id ? { ...w, mode } : mode === "minimized" ? w : { ...w, mode: "minimized" }))
    );
  const close = (id: string) => setWindows((prev) => prev.filter((w) => w.id !== id));
  const showToast = (message: string) => {
    setToast(message);
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 3600);
  };

  const api = useMemo(() => ({ openCompose }), [openCompose]);
  const maximized = windows.find((w) => w.mode === "maximized");

  return (
    <ComposeContext.Provider value={api}>
      {children}
      {allowed && windows.length > 0 && (
        <div className="fixed bottom-0 right-0 sm:right-4 z-40 flex items-end gap-2.5 pointer-events-none max-w-full">
          {windows
            .filter((w) => w !== maximized)
            .map((w) => (
              <div key={w.id} className="pointer-events-auto">
                <ComposeWindow
                  win={w}
                  onMode={(mode) => setMode(w.id, mode)}
                  onClose={() => close(w.id)}
                  onToast={showToast}
                  suggest={suggest}
                />
              </div>
            ))}
        </div>
      )}
      {allowed && maximized && (
        <ComposeWindow
          key={maximized.id}
          win={maximized}
          onMode={(mode) => setMode(maximized.id, mode)}
          onClose={() => close(maximized.id)}
          onToast={showToast}
          suggest={suggest}
        />
      )}
      {toast && (
        <div
          role="status"
          className="fixed bottom-[calc(4.5rem+env(safe-area-inset-bottom))] left-3.5 right-3.5 md:left-6 md:right-auto md:bottom-6 z-[60] bg-[#0A0A0A] text-white text-[13px] font-semibold px-4 py-2.5 rounded-[12px] shadow-lg flex items-center gap-2.5"
        >
          <Check className="w-4 h-4 text-[#1a73e8] shrink-0" />
          <span>{toast}</span>
        </div>
      )}
    </ComposeContext.Provider>
  );
}

export function useCompose(): ComposeApi {
  return useContext(ComposeContext) ?? NO_PROVIDER;
}
