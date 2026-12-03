"""A `show_drafts` step without a case: the waiting drafts that fit what the owner named (a person, a property, a case
ref, or "the one just made"). One is shown; several are listed for him to choose. Read-only: nothing is drafted."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.contracts import ActionType, PlanStep
from app.core.ids import case_ref
from app.core.language import detect_language
from app.db.enums import ActionStatus, ApprovalStatus
from app.db.models import ActionRow, Approval, Case, ChannelIdentity
from app.pipeline import case_repo, owner_commands
from app.pipeline.concierge_base import Ctx, StepResult, failed
from app.pipeline.concierge_sanitize import shown_name
from app.pipeline.named_records import people_named, units_matching

MAX_PENDING = 50
MAX_LISTED = 5
_DRAFT_TYPES = (ActionType.reply_draft, ActionType.request_contractor)
_TEXT = {
    "en": (
        "I find no draft waiting for that.",
        "Several drafts are waiting. Which one do you mean?",
        "Here is the draft waiting for {who}.",
    ),
    "nl": (
        "Ik vind daar geen wachtend concept voor.",
        "Er wachten meerdere concepten. Welke bedoelt u?",
        "Hier is het wachtende concept voor {who}.",
    ),
}
Found = tuple[ActionRow, UUID]  # the draft and its approval


def find(ctx: Ctx, step: PlanStep) -> StepResult:
    none, several, here = _TEXT.get(detect_language(ctx.question), _TEXT["en"])
    with Session(ctx.engine) as session:
        waiting = _fitting(session, ctx.company_id, step)
        if not waiting:
            return failed(step, none)
        if len(waiting) > 1 and step.pick != "latest":
            labels = "\n".join(f"- {_label(session, ctx.company_id, action)}" for action, _ in waiting[:MAX_LISTED])
            return StepResult(step.intent, True, f"{several}\n{labels}", None, None)
        action, approval_id = waiting[0]
        who = _label(session, ctx.company_id, action)
        data = {  # the card is rendered from the approval itself
            "approval_ids": [str(approval_id)],
            "case_id": str(action.case_id) if action.case_id else None,
            "draft_version": action.draft_version,
        }
    return StepResult(step.intent, True, here.format(who=who), data, None)


def _fitting(session: Session, company_id: UUID, step: PlanStep) -> list[Found]:
    """Waiting drafts that fit every name the step carries, newest first, one per case."""
    query = (
        select(ActionRow, Approval.id)
        .join(Approval, Approval.action_id == ActionRow.id)
        .where(
            ActionRow.company_id == company_id,
            ActionRow.type.in_(_DRAFT_TYPES),
            ActionRow.status == ActionStatus.pending_approval,
            Approval.company_id == company_id,
            Approval.status == ApprovalStatus.pending,
        )
        .order_by(Approval.created_at.desc(), Approval.id.desc())
        .limit(MAX_PENDING)
    )
    found: dict[object, Found] = {}
    for action, approval_id in session.execute(query):
        if _fits(session, company_id, step, action):
            found.setdefault(action.case_id or action.id, (action, approval_id))
    return list(found.values())


def _fits(session: Session, company_id: UUID, step: PlanStep, action: ActionRow) -> bool:
    case = case_repo.get_case(session, company_id, action.case_id) if action.case_id else None
    ref = (step.task_ref or "").strip().lstrip("#").lower()
    if ref and (case is None or case_ref(case.id) != ref):
        return False
    if step.place:
        units = [u.id for u in units_matching(session, company_id, step.place)]
        if case is None or case.unit_id not in units:
            return False
    return not step.person or _for_person(session, company_id, step.person, case, action)


def _for_person(session: Session, company_id: UUID, name: str, case: Case | None, action: ActionRow) -> bool:
    payload = action.payload or {}
    addressed = {str(payload.get(k) or "").lower() for k in ("owner_to", "compose_to", "suggested_to", "to")} - {""}
    if "@" in name:
        return name.lower() in addressed
    people = [p.id for p in people_named(session, company_id, name)]
    if not people:
        return False
    if case is not None and case.primary_person_id in people:
        return True
    identities = session.scalars(
        select(ChannelIdentity.identity).where(
            ChannelIdentity.company_id == company_id, ChannelIdentity.person_id.in_(people)
        )
    )
    return any(str(identity).lower() in addressed for identity in identities)


def _label(session: Session, company_id: UUID, action: ActionRow) -> str:
    subject = str((action.payload or {}).get("subject") or "")
    who = ""
    ref = ""
    if action.case_id:
        who = owner_commands.case_label(session, case_repo.get_case(session, company_id, action.case_id))
        ref = f" (ref {case_ref(action.case_id)})"
    return shown_name(f"{who} {subject}".strip() or "a new mail") + ref
