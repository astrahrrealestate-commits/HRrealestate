"""Adaptive live progress labels and finish-time estimates (ETA) for streamed Super Agent turns."""

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.contracts import ConciergePlan, Intent, PlanStep
from app.pipeline.concierge_chain import batches

UNDERSTAND_SEC = 4
MIN_ETA_SEC = 1

_STEP_WEIGHT_SEC: dict[Intent, int] = {
    Intent.query_data: 7,
    Intent.draft_reply: 7,
    Intent.compose_mail: 7,
    Intent.read_document: 5,
    Intent.search_inbox: 4,
    Intent.find_document: 4,
    Intent.file_document: 3,
    Intent.calendar: 3,
    Intent.chase_now: 3,
    Intent.rent_status: 3,
    Intent.list_tasks: 2,
    Intent.list_waiting: 2,
    Intent.briefing_now: 2,
    Intent.pause: 2,
    Intent.resume: 2,
    Intent.case_status: 2,
    Intent.show_drafts: 2,
    Intent.reschedule_wait: 2,
    Intent.mark_received: 2,
    Intent.create_task: 2,
    Intent.task_done: 2,
    Intent.task_snooze: 2,
    Intent.remember: 2,
    Intent.open_view: 1,
    Intent.clarify: 1,
    Intent.answer: 3,
}

_ACTIVE_LABEL: dict[Intent, str] = {
    Intent.query_data: "Querying verified portfolio data",
    Intent.search_inbox: "Searching inbox threads",
    Intent.find_document: "Finding matching documents",
    Intent.read_document: "Reading document pages",
    Intent.draft_reply: "Preparing draft reply",
    Intent.compose_mail: "Composing email draft",
    Intent.show_drafts: "Loading pending drafts",
    Intent.calendar: "Checking Google Calendar availability",
    Intent.remember: "Saving company rule",
    Intent.case_status: "Checking case status",
    Intent.chase_now: "Preparing follow-up chaser",
    Intent.reschedule_wait: "Updating wait reminder",
    Intent.mark_received: "Recording received update",
    Intent.create_task: "Creating task",
    Intent.task_done: "Marking task complete",
    Intent.task_snooze: "Snoozing task",
    Intent.rent_status: "Checking rent ledger status",
    Intent.file_document: "Filing document",
    Intent.list_tasks: "Listing open tasks",
    Intent.list_waiting: "Listing waiting items",
    Intent.briefing_now: "Preparing portfolio briefing",
    Intent.pause: "Pausing outgoing sends",
    Intent.resume: "Resuming outgoing sends",
    Intent.open_view: "Preparing view",
    Intent.clarify: "Preparing clarification options",
    Intent.answer: "Drafting reply",
}

_DONE_LABEL: dict[Intent, str] = {
    Intent.query_data: "Queried verified portfolio records",
    Intent.search_inbox: "Searched inbox threads",
    Intent.find_document: "Found matching documents",
    Intent.read_document: "Read document pages",
    Intent.draft_reply: "Prepared draft reply",
    Intent.compose_mail: "Prepared email draft",
    Intent.show_drafts: "Loaded pending drafts",
    Intent.calendar: "Checked Google Calendar",
    Intent.remember: "Processed company rule",
    Intent.case_status: "Checked case status",
    Intent.chase_now: "Prepared follow-up chaser",
    Intent.reschedule_wait: "Updated wait reminder",
    Intent.mark_received: "Recorded received update",
    Intent.create_task: "Created task",
    Intent.task_done: "Marked task complete",
    Intent.task_snooze: "Snoozed task",
    Intent.rent_status: "Checked rent ledger",
    Intent.file_document: "Filed document",
    Intent.list_tasks: "Listed open tasks",
    Intent.list_waiting: "Listed waiting items",
    Intent.briefing_now: "Prepared portfolio briefing",
    Intent.pause: "Paused outgoing sends",
    Intent.resume: "Resumed outgoing sends",
}


def step_weight(step: PlanStep, *, needs_research: bool = False, deep: bool = False, has_reply: bool = False) -> int:
    """Estimated execution duration in seconds for one step after planning."""
    if step.intent is Intent.answer:
        if needs_research:
            return 18 if deep else 8
        return 1 if has_reply else 3
    if step.intent is Intent.calendar and step.calendar_action in ("show", None):
        return 2
    return _STEP_WEIGHT_SEC.get(step.intent, 2)


def step_active_label(step: PlanStep, *, needs_research: bool = False, deep: bool = False) -> str:
    """Concise live status text describing what `step` is actively doing."""
    if step.intent is Intent.answer and needs_research:
        return "Running deep research across records & documents" if deep else "Searching records & emails"
    if step.intent is Intent.calendar:
        if step.calendar_action == "show":
            return "Fetching upcoming calendar visits"
        if step.calendar_action == "search":
            return "Searching calendar appointments"
        if step.calendar_action == "reschedule":
            return "Preparing calendar reschedule"
    return _ACTIVE_LABEL.get(step.intent, "Working on request")


def step_done_label(step: PlanStep) -> str | None:
    """Completed micro-step label pushed once a step finishes, or None for silent steps."""
    return _DONE_LABEL.get(step.intent)


def batch_active_label(steps: Sequence[PlanStep], *, needs_research: bool = False, deep: bool = False) -> str:
    """Active status label for one execution batch (combines parallel reads cleanly)."""
    labels: list[str] = []
    for st in steps:
        lbl = step_active_label(st, needs_research=needs_research, deep=deep)
        if lbl not in labels:
            labels.append(lbl)
    if not labels:
        return "Analyzing request"
    if len(labels) == 1:
        return f"{labels[0]}..."
    if len(labels) == 2:
        return f"{labels[0]} & {labels[1].lower()}..."
    return f"{labels[0]}, {labels[1].lower()} & more..."


def remaining_eta_seconds(
    remaining_steps: Sequence[PlanStep],
    *,
    needs_research: bool = False,
    deep: bool = False,
    has_reply: bool = False,
    understand_count: int = 0,
) -> int:
    """Batch-aware ETA in seconds for the remaining plan steps (`max(batch) + 1` for parallel reads)."""
    total = max(0, understand_count) * UNDERSTAND_SEC
    if not remaining_steps:
        return max(MIN_ETA_SEC, total)
    for batch in batches(remaining_steps):
        weights = [
            step_weight(remaining_steps[idx], needs_research=needs_research, deep=deep, has_reply=has_reply)
            for idx in batch
        ]
        total += (max(weights) + 1) if len(weights) > 1 else weights[0]
    return max(MIN_ETA_SEC, total)


def estimate_eta_seconds(plan: ConciergePlan, *, understand_count: int = 0) -> int:
    """Estimated seconds remaining immediately after `ConciergePlan` arrives."""
    if not plan.in_scope or not plan.steps:
        return MIN_ETA_SEC
    has_reply = bool(plan.reply and plan.reply.strip())
    return remaining_eta_seconds(
        plan.steps,
        needs_research=plan.needs_research,
        deep=plan.deep,
        has_reply=has_reply,
        understand_count=understand_count,
    )


@dataclass
class TurnProgress:
    """Thread-safe adaptive progress emitter tracking active label & remaining ETA for one streamed turn."""

    emit: Callable[[dict[str, Any]], None]
    _steps: list[PlanStep] = field(default_factory=list)
    _needs_research: bool = False
    _deep: bool = False
    _has_reply: bool = False
    _understand_left: int = 0
    _done_indices: set[int] = field(default_factory=set)
    _started_indices: set[int] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def emit_stage(self, stage: str, label: str, eta_seconds: int | None = None, *, step: str | None = None) -> None:
        payload: dict[str, Any] = {"stage": stage, "label": label}
        if eta_seconds is not None:
            payload["eta_seconds"] = max(MIN_ETA_SEC, int(eta_seconds))
        if step:
            payload["step"] = step
        self.emit(payload)

    def set_plan(self, plan: ConciergePlan, *, understand_count: int = 0) -> None:
        with self._lock:
            self._steps = list(plan.steps) if plan.in_scope else []
            self._needs_research = plan.needs_research
            self._deep = plan.deep
            self._has_reply = bool(plan.reply and plan.reply.strip())
            self._understand_left = max(0, understand_count)
            self._done_indices.clear()
            self._started_indices.clear()
            eta = estimate_eta_seconds(plan, understand_count=understand_count)
            if not self._steps:
                label = "Preparing reply..." if plan.in_scope else "Applying policy bounds..."
            elif understand_count > 0:
                label = "Reading latest message details..."
            else:
                first_batch = [self._steps[i] for i in batches(self._steps)[0]]
                label = batch_active_label(first_batch, needs_research=self._needs_research, deep=self._deep)
        self.emit_stage("executing", label, eta)

    def mark_understood_one(self) -> None:
        with self._lock:
            if self._understand_left > 0:
                self._understand_left -= 1
            eta = self._eta_locked()
            next_label = self._next_active_label_locked()
        self.emit_stage(
            "executing",
            "Reading latest message details..." if self._understand_left > 0 else next_label,
            eta,
            step="Analyzed latest inbound message",
        )

    def on_step_event(self, event_label: str) -> None:
        """Accepts `"start:<intent>"` / `"done:<intent>"` (tolerant of `rest_plan` filtering) or tool labels."""
        if event_label.startswith(("start:", "done:")):
            kind, _, intent_name = event_label.partition(":")
            with self._lock:
                idx = self._find_step_index_locked(intent_name, started=(kind == "done"))
                step_obj = self._steps[idx] if idx is not None else None
                if idx is not None:
                    if kind == "start":
                        self._started_indices.add(idx)
                    else:
                        self._started_indices.add(idx)
                        self._done_indices.add(idx)
                eta = self._eta_locked()
                if kind == "start" and step_obj is not None:
                    label = f"{step_active_label(step_obj, needs_research=self._needs_research, deep=self._deep)}..."
                    done_msg = None
                else:
                    label = self._next_active_label_locked()
                    done_msg = step_done_label(step_obj) if step_obj is not None else None
            self.emit_stage("executing", label, eta, step=done_msg)
            return

        with self._lock:
            eta = max(MIN_ETA_SEC, self._eta_locked() - 1)
        self.emit_stage("executing", f"{event_label}...", eta, step=event_label)

    def _find_step_index_locked(self, intent_name: str, *, started: bool) -> int | None:
        pool = self._started_indices if started else set()
        # On "done", prefer already-started undone steps matching intent; on "start", prefer unstarted undone steps.
        for i, st in enumerate(self._steps):
            if i in self._done_indices or st.intent.value != intent_name:
                continue
            if started and i in pool:
                return i
            if not started and i not in self._started_indices:
                return i
        for i, st in enumerate(self._steps):
            if i not in self._done_indices and st.intent.value == intent_name:
                return i
        return None

    def _remaining_steps_locked(self) -> list[PlanStep]:
        return [s for i, s in enumerate(self._steps) if i not in self._done_indices]

    def _eta_locked(self) -> int:
        return remaining_eta_seconds(
            self._remaining_steps_locked(),
            needs_research=self._needs_research,
            deep=self._deep,
            has_reply=self._has_reply,
            understand_count=self._understand_left,
        )

    def _next_active_label_locked(self) -> str:
        rem = self._remaining_steps_locked()
        if not rem:
            return "Finalizing response..."
        first_batch = [rem[i] for i in batches(rem)[0]]
        return batch_active_label(first_batch, needs_research=self._needs_research, deep=self._deep)
