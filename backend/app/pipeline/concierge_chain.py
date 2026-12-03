"""The order a plan's steps run in (ADR 0027).

Slow reads next to each other (search, documents, data) run together, each handler on its own session. Every other
step runs alone, in plan order, so a change is never overtaken by the reads after it. A step that uses an earlier one
runs after it and gets the case that step returned: exactly one, or the newest when the plan asked for the latest. None
or several is said to the owner, never guessed. The earlier step's text goes on as sanitised data only.
"""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import replace
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import Direction, Intent, PlanStep
from app.core.language import detect_language
from app.db.models import CaseLink, MessageRow, UnderstandingRow
from app.pipeline import case_repo, owner_commands, understand
from app.pipeline.concierge_base import STEP_FAILED, Ctx, StepResult, failed, is_transient, log
from app.pipeline.concierge_handover import produced_cases
from app.pipeline.concierge_sanitize import sanitize, shown_name

RunOne = Callable[[Ctx, PlanStep], StepResult]

# the reads that wait on search, embeddings or a model; the plain listings take milliseconds and stay in turn
PARALLEL = frozenset({Intent.search_inbox, Intent.find_document, Intent.read_document, Intent.query_data})
_MUST_HAVE_CASE = frozenset(
    {
        Intent.case_status,
        Intent.draft_reply,
        Intent.show_drafts,
        Intent.chase_now,
        Intent.reschedule_wait,
        Intent.mark_received,
        Intent.create_task,  # a task made from a lookup that found nothing would be made from nothing
    }
)
_MAY_HAVE_CASE = frozenset({Intent.find_document, Intent.read_document, Intent.open_view})
_DRAFTS = frozenset({Intent.draft_reply, Intent.show_drafts})
MAX_HANDOVER = 600
MAX_CHOICES = 3
MAX_TOPIC = 60

NOT_EARLIER = "That step can only build on an earlier step of the same request, so I did not run it."
PRODUCER_FAILED = "I did not do the next part: the lookup before it did not work."
NO_CASE = "I found no case in what that lookup returned, so I did not do the next part."
NOT_AMONG = "The case chosen is not among what the lookup returned, so I did not do the next part."
WHICH = {
    "en": "Which one do you mean? Name it and I will carry on:",
    "nl": "Welke bedoelt u? Noem hem, dan ga ik verder:",
}


def batches(steps: Sequence[PlanStep]) -> list[list[int]]:
    """Step indexes in the order they run; the indexes of one batch run together."""
    ordered: list[list[int]] = []
    reads: list[int] = []
    for at, step in enumerate(steps):
        if step.intent not in PARALLEL or step.uses_step in reads:
            ordered += [reads] if reads else []
            reads = []
        if step.intent in PARALLEL:
            reads.append(at)
        else:
            ordered.append([at])
    return ordered + ([reads] if reads else [])


def run(ctx: Ctx, steps: Sequence[PlanStep], run_one: RunOne) -> list[StepResult]:
    """Every step's result, in plan order. A transient error of any step propagates, so the turn is retried."""
    done: list[StepResult] = []
    for batch in batches(steps):
        if len(batch) == 1:
            done.append(_step(ctx, steps, batch[0], done, run_one))
            continue
        before = tuple(done)
        with ThreadPoolExecutor(max_workers=len(batch)) as pool:
            running = [pool.submit(copy_context().run, _step, ctx, steps, at, before, run_one) for at in batch]
        done += [future.result() for future in running]
    return done


def _step(ctx: Ctx, steps: Sequence[PlanStep], at: int, done: Sequence[StepResult], run_one: RunOne) -> StepResult:
    step = steps[at]
    mine = replace(ctx, step_index=at)
    if step.uses_step is None:
        return run_one(mine, step)
    if not 0 <= step.uses_step < at:
        return failed(step, NOT_EARLIER)
    earlier = done[step.uses_step]
    if not earlier.ok:
        return failed(step, PRODUCER_FAILED)
    try:
        return _chained(mine, step, earlier, steps[step.uses_step], run_one)
    except Exception as exc:  # the handover's own error fails this step only, as a handler's error does
        if is_transient(exc):
            raise
        log.warning("concierge.handover_failed", company_id=str(ctx.company_id), error=type(exc).__name__)
        return failed(step, STEP_FAILED)


def _chained(ctx: Ctx, step: PlanStep, earlier: StepResult, producer: PlanStep, run_one: RunOne) -> StepResult:
    ctx = replace(ctx, handover=sanitize(earlier.summary)[:MAX_HANDOVER], handover_topic=_topic(producer))
    if step.intent not in _MUST_HAVE_CASE | _MAY_HAVE_CASE:
        return run_one(ctx, step)
    with Session(ctx.engine) as session:
        found = produced_cases(session, ctx.company_id, earlier)
    chosen = _chosen(step, found)
    if chosen is None:
        if step.intent in _MAY_HAVE_CASE and step.case_id is None:
            return run_one(ctx, step)
        return failed(step, _why_not(ctx, step, found))
    if step.intent in _DRAFTS:
        _read_latest(ctx, chosen)
    ctx = replace(ctx, handed_case=chosen, known_cases=ctx.known_cases | {chosen})
    return run_one(ctx, step.model_copy(update={"case_id": chosen}))


def _topic(producer: PlanStep) -> str:
    """What a search step looked for, as a short plain phrase fit for a mail subject; nothing for other producers."""
    if producer.intent not in (Intent.search_inbox, Intent.find_document):
        return ""
    words = shown_name(producer.text or "")
    return words if len(words) <= MAX_TOPIC else words[:MAX_TOPIC].rsplit(" ", 1)[0]


def _chosen(step: PlanStep, found: Sequence[UUID]) -> UUID | None:
    if step.case_id is not None:
        return step.case_id if step.case_id in found else None
    if len(found) == 1 or (found and step.pick == "latest"):
        return found[0]
    return None


def _why_not(ctx: Ctx, step: PlanStep, found: Sequence[UUID]) -> str:
    if not found:
        return NO_CASE
    if step.case_id is not None:
        return NOT_AMONG
    with Session(ctx.engine) as session:
        labels = [
            owner_commands.case_label(session, case_repo.get_case(session, ctx.company_id, c))
            for c in found[:MAX_CHOICES]
        ]
    lines = "\n".join(f"- {shown_name(label)}" for label in labels)  # a name may be a sender's own
    return f"{WHICH.get(detect_language(ctx.question), WHICH['en'])}\n{lines}"


def _read_latest(ctx: Ctx, case_id: UUID) -> None:
    """A case a lookup turned up may hold a message nobody read yet; drafting needs it read."""
    with Session(ctx.engine) as session:
        message_id = session.scalar(
            select(MessageRow.id)
            .join(CaseLink, CaseLink.message_id == MessageRow.id)
            .where(
                CaseLink.company_id == ctx.company_id,
                CaseLink.case_id == case_id,
                MessageRow.company_id == ctx.company_id,
                MessageRow.direction == Direction.inbound,
            )
            .order_by(MessageRow.sent_at.desc(), MessageRow.id.desc())
            .limit(1)
        )
        read = message_id and session.scalar(
            select(UnderstandingRow.id).where(
                UnderstandingRow.company_id == ctx.company_id, UnderstandingRow.message_id == message_id
            )
        )
    if message_id is None or read:
        return
    try:
        understand.understand_message(ctx.engine, ctx.settings, message_id, record_failure=False)
    except Exception as exc:  # the draft step then says the message is still being processed
        if is_transient(exc):
            raise
        log.warning("concierge.handover_understand_failed", message_id=str(message_id), error=type(exc).__name__)
