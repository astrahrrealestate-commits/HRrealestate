"use client";

import React from "react";
import { usePathname } from "next/navigation";
import { Sidebar } from "@/components/layout/Sidebar";
import { AskEstateOSPanel } from "@/components/assistant/AskEstateOSPanel";

/**
 * The part of the screen that stays put between pages: the left navigation and Astra assistant panel are mounted
 * once here, so moving between sections swaps only the page content with zero Astra remount or hard refresh.
 */
export function AppFrame({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  if (pathname === "/login") return <>{children}</>;

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-[#0A1B2F]">
      <Sidebar />
      <div className="flex-1 min-w-0 h-dvh overflow-hidden relative">
        {children}
        <AskEstateOSPanel persistentShell />
      </div>
    </div>
  );
}
