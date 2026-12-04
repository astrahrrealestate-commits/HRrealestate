"use client";

import React, { useState } from "react";
import { ChevronDown, Clock, Inbox, UserCheck } from "lucide-react";
import type { CategoryNextAction } from "@/lib/api";
import { ThreadRow, type ThreadRowItem } from "@/components/ui/ThreadRow";
import { cn } from "@/lib/utils";

export interface CommitmentsRadarPanelProps {
  label: string;
  waitingForUs: CategoryNextAction[];
  waitingForOther: CategoryNextAction[];
  waitingForUsTotal: number;
  waitingForOtherTotal: number;
  hasMoreRadar: boolean;
  actionToThreadRow: (action: CategoryNextAction) => ThreadRowItem;
  onOpenAction?: (action: CategoryNextAction) => void;
  onAskAstra?: (action: CategoryNextAction) => void;
  onChaseFollowup?: (action: CategoryNextAction) => void;
  onResolveFollowup?: (action: CategoryNextAction) => void;
  onLoadMoreRadar?: () => void;
  radarRef?: React.RefObject<HTMLDivElement | null>;
}

export function CommitmentsRadarPanel({
  label,
  waitingForUs,
  waitingForOther,
  waitingForUsTotal,
  waitingForOtherTotal,
  hasMoreRadar,
  actionToThreadRow,
  onOpenAction,
  onAskAstra,
  onChaseFollowup,
  onResolveFollowup,
  onLoadMoreRadar,
  radarRef,
}: CommitmentsRadarPanelProps) {
  const [collapsed, setCollapsed] = useState(false);

  if (waitingForUs.length === 0 && waitingForOther.length === 0) {
    return null;
  }

  return (
    <div ref={radarRef} className="pt-2 border-t border-[var(--line)] space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-[12px] font-semibold uppercase tracking-wider text-[var(--ink-3)]">
          Commitments &amp; Chasing Radar · {label}
        </h3>
        <div className="flex items-center gap-2">
          <span className="text-[11px] text-[var(--ink-3)] tabular-nums">
            {waitingForUsTotal + waitingForOtherTotal} tracked
          </span>
          <button
            type="button"
            onClick={() => setCollapsed((prev) => !prev)}
            className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--ink-2)] hover:text-[var(--ink)] px-1.5 py-0.5 rounded hover:bg-[var(--selected)] cursor-pointer"
          >
            <span>{collapsed ? "Show" : "Hide"}</span>
            <ChevronDown className={cn("w-3 h-3 transition-transform", !collapsed && "rotate-180")} />
          </button>
        </div>
      </div>

      {!collapsed && (
        <div className="space-y-3">
          {/* Subsection 1: Owed by Us */}
          <div className="rounded-xl border border-[var(--line)] bg-white overflow-hidden">
            <div className="px-3.5 py-2 border-b border-[var(--line)]/60 bg-[var(--bg)]/40 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                <Inbox className="w-3.5 h-3.5 text-[var(--accent-ink)] shrink-0 stroke-[1.5]" />
                <span className="text-[12.5px] font-semibold text-[var(--ink)] truncate">
                  Owed by Us
                </span>
              </div>
              <span className="text-[11px] font-semibold tabular-nums text-[var(--ink-2)]">
                {waitingForUs.length < waitingForUsTotal
                  ? `${waitingForUs.length} of ${waitingForUsTotal}`
                  : waitingForUsTotal}
              </span>
            </div>
            {waitingForUs.length > 0 ? (
              <div className="divide-y divide-[var(--line)]/50">
                {waitingForUs.map((item) => {
                  const isDraftReady = Boolean(item.has_draft || item.approval_id !== null);
                  return (
                    <ThreadRow
                      key={item.id}
                      t={actionToThreadRow(item)}
                      actionLabel={isDraftReady ? "Review draft" : undefined}
                      onSelect={() => onOpenAction?.(item)}
                      onDone={onResolveFollowup ? () => onResolveFollowup(item) : undefined}
                      onAskAstra={onAskAstra ? () => onAskAstra(item) : undefined}
                    />
                  );
                })}
              </div>
            ) : (
              <p className="px-3.5 py-4 text-[12px] text-[var(--ink-3)]">
                No overdue replies or open promises owed by us.
              </p>
            )}
          </div>

          {/* Subsection 2: Owed by Others */}
          <div className="rounded-xl border border-[var(--line)] bg-white overflow-hidden">
            <div className="px-3.5 py-2 border-b border-[var(--line)]/60 bg-[var(--bg)]/40 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 min-w-0">
                {waitingForOther.length > 0 ? (
                  <Clock className="w-3.5 h-3.5 text-[var(--ink-2)] shrink-0 stroke-[1.5]" />
                ) : (
                  <UserCheck className="w-3.5 h-3.5 text-[var(--ink-3)] shrink-0 stroke-[1.5]" />
                )}
                <span className="text-[12.5px] font-semibold text-[var(--ink)] truncate">
                  Owed by Others
                </span>
              </div>
              <span className="text-[11px] font-semibold tabular-nums text-[var(--ink-2)]">
                {waitingForOther.length < waitingForOtherTotal
                  ? `${waitingForOther.length} of ${waitingForOtherTotal}`
                  : waitingForOtherTotal}
              </span>
            </div>
            {waitingForOther.length > 0 ? (
              <div className="divide-y divide-[var(--line)]/50">
                {waitingForOther.map((item) => {
                  const hasDraft = Boolean(item.has_draft || item.approval_id !== null);
                  const canChase =
                    !hasDraft && ((item.overdue_days ?? 0) > 0 || item.wait_status === "escalated");
                  return (
                    <ThreadRow
                      key={item.id}
                      t={actionToThreadRow(item)}
                      actionLabel={
                        hasDraft ? ((item.chase_count ?? 0) > 0 ? "Review chaser" : "Review draft") : undefined
                      }
                      onSelect={() => onOpenAction?.(item)}
                      onChase={canChase && onChaseFollowup ? () => onChaseFollowup(item) : undefined}
                      onDone={onResolveFollowup ? () => onResolveFollowup(item) : undefined}
                      onAskAstra={onAskAstra ? () => onAskAstra(item) : undefined}
                    />
                  );
                })}
              </div>
            ) : (
              <p className="px-3.5 py-4 text-[12px] text-[var(--ink-3)]">
                Nothing overdue or awaited from third parties in {label}.
              </p>
            )}
          </div>

          {hasMoreRadar && (
            <button
              type="button"
              onClick={onLoadMoreRadar}
              className="w-full py-2 text-center text-[12px] font-semibold text-[var(--accent-ink)] hover:bg-[var(--selected)] rounded-lg border border-[var(--line)] cursor-pointer transition-colors"
            >
              Load more commitments &amp; waits
            </button>
          )}
        </div>
      )}
    </div>
  );
}
