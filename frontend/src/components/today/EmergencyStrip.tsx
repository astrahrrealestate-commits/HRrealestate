"use client";

import React from "react";
import Link from "next/link";
import { AlertTriangle, ArrowRight } from "lucide-react";
import { useLanguage } from "@/context/LanguageContext";

interface EmergencyStripProps {
  emergencyCount: number;
  href: string;
}

/**
 * Conditional high-contrast alert bar shown only when `pulse.emergencyCount > 0`.
 * This is the only red-accented element on the dashboard so critical incidents stand out immediately.
 */
export function EmergencyStrip({ emergencyCount, href }: EmergencyStripProps) {
  const { t } = useLanguage();

  if (emergencyCount <= 0) return null;

  return (
    <div
      role="region"
      aria-label="Emergency alert"
      data-testid="emergency-strip"
      className="rounded-xl border border-[#E14D12]/35 bg-[#E14D12]/[0.05] px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-3"
    >
      <div className="flex items-center gap-2.5 min-w-0">
        <AlertTriangle className="w-4 h-4 text-[#E14D12] shrink-0 stroke-[1.75]" />
        <p className="text-[13px] text-[var(--ink)] leading-snug">
          <span className="font-mono font-bold text-[#E14D12] tabular-nums mr-1.5">
            {emergencyCount}
          </span>
          <span className="font-medium">
            {emergencyCount === 1 ? t("today.emergency_singular") : t("today.emergency_plural")}
          </span>
        </p>
      </div>

      <Link
        href={href}
        className="inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#E14D12] hover:bg-[#c9420e] text-white text-xs font-semibold transition-colors shrink-0 self-start sm:self-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#E14D12] focus-visible:ring-offset-2"
      >
        <span>{t("today.review_now")}</span>
        <ArrowRight className="w-3.5 h-3.5 stroke-[1.75]" />
      </Link>
    </div>
  );
}
