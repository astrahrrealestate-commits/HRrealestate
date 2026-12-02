"""Propose stage (#4): proposer agent → draft quality → rules engine → actions, approvals and owner tasks.

Replay-safe: actions carry `context_ref = [message_id]`, and a message that already has actions is not proposed
again. A failed proposer never drops the message: Harjot gets a "could not draft" notice to approve or dismiss.
A message that needs an answer and comes back without a reply draft is asked for again, then gets a notice saying so.
Since M13 every proposal and owner redraft reads the message's dossier (`proposer/v11`). A reply that only
acknowledges or promises to come back is redrafted once with feedback; if it still is, no reply is offered and the
card says to draft with Astra. An owner-requested draft passes the owner's sanitised guidance and a key; its reply
then also gets an ActionRevision under that key, so the turn's retry finds it. The redraft module reuses
`load_message`, `guided_reply` and `rule_context` for messages that already had a proposal.
"""

from uuid import UUID

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.context.message_origin import is_owner_authored
from app.contracts import Action, ActionType, Channel, NotifyOwnerPayload, ReplyDraftPayload, Understanding
from app.core.email_signals import is_automated_sender, is_bounce_message, is_ooo_message
from app.core.errors import AgentFailedError
from app.core.logging import get_logger
from app.core.settings import Settings
from app.db.models import MessageRow, UnderstandingRow
from app.llm.agents.proposer import proposer_prompt, proposer_spec
from app.llm.calls import CallContext, run_agent
from app.llm.embeddings import TextEmbedder, build_embedder
from app.pipeline import case_repo
from app.pipeline.draft_claims import clean_variants
from app.pipeline.draft_language import any_language_mismatch, language_feedback, normalize_variants_signoffs
from app.pipeline.draft_quality import usable_variants
from app.pipeline.draft_scope import wants_draft
from app.pipeline.propose_load import Loaded, load, with_defaults
from app.pipeline.propose_persist import ProposeResult, existing, lock_message, persist, record_draft
from app.pipeline.rules import RuleContext, RuleDecision, apply_rules

__all__ = [
    "FALLBACK_RATIONALE", "NO_REPLY_DRAFTED", "NO_REPLY_FEEDBACK", "NO_REPLY_RATIONALE", "NO_USABLE_DRAFT",
    "Loaded", "ProposeResult", "guided_reply", "load_message", "lock_message", "propose_for_message", "record_draft",
    "rule_context", "with_defaults",
]  # fmt: skip

log = get_logger(__name__)
FALLBACK_RATIONALE = "Proposer failed"  # the "could not draft" notice; callers tell it apart from a real draft
NO_USABLE_DRAFT = (
    "No usable draft: the drafts for this message only acknowledged it, or claimed something that did not happen "
    "(an attachment, a received payment, a changed detail). Draft the reply with Astra."
)
QUALITY_FEEDBACK = (
    "Every variant only thanked the sender, confirmed receipt or promised to come back. Answer the message on "
    "substance from the data; ask only for what the data, the attachments and the law do not settle."
)


CLAIMS_FEEDBACK = {
    "attachment": "said files are attached or enclosed (a reply carries no attachments)",
    "payment": "said a payment was received or verified (no payment is verified here; ask for proof instead)",
    "details": "said an address or other detail was changed (nothing here changes it; ask what should change)",
}


def _claims_feedback(kinds: list[str]) -> str:
    said = "; ".join(CLAIMS_FEEDBACK[k] for k in kinds)
    return f"An earlier variant {said}. Remove that claim: state only what the data shows, and ask for what is missing."


NO_REPLY_RATIONALE = "No reply drafted"  # app.outcomes.draft_report counts it with the generic ones
NO_REPLY_DRAFTED = (
    "No reply was drafted for this message, though it should have one. Check the notes; Astra can draft it."
)
NO_REPLY_FEEDBACK = (
    "This message needs an answer but there was no reply_draft. Include exactly one reply_draft to the person who"
    " wrote. Leave it out only when the rules above or Harjot's standing rules forbid replying, or the writer is an"
    " automated or answering-service address, and say why in a notify_owner."
)
_CARRIED = (ActionType.escalate, ActionType.notify_owner)  # what Harjot must see first, in this order


def _notice(case_id: UUID, text: str, why: str) -> Action:
    return Action(
        type=ActionType.notify_owner, case_id=case_id, payload=NotifyOwnerPayload(kind="notify_owner", text=text),
        rationale=why, context_ref=[], draft_version=1,
    )  # fmt: skip


def _fallback(case_id: UUID) -> list[Action]:
    text = "EstateOS could not draft a reply for a new message on this case. Please look at it yourself."
    return [_notice(case_id, text, FALLBACK_RATIONALE)]


def _run_proposer(engine: Engine, settings: Settings, loaded: Loaded) -> list[Action]:
    spec = proposer_spec(loaded.ctx)
    ctx = CallContext(loaded.company_id, "proposer", message_ids=loaded.message_ids)
    result = run_agent(engine, settings, spec, proposer_prompt(loaded.ctx), ctx)
    return [_trusted(a, loaded) for a in result.output.actions]


def _keep_usable(
    actions: list[Action],
    ledger: str = "",
    claims: list[str] | None = None,
    *,
    target_lang: str | None = None,
    check_language: bool = False,
) -> list[Action] | None:
    """Generic variants and variants claiming something that did not happen dropped (their claim kinds are added to
    `claims`); None when a reply is left with fewer than two (it must be redrafted)."""
    out: list[Action] = []
    for a in actions:
        if isinstance(a.payload, ReplyDraftPayload):
            honest, kinds = clean_variants(a.payload.body_variants, ledger)
            if claims is not None:
                claims.extend(k for k in kinds if k not in claims)
            good = usable_variants(honest)
            if len(good) < 2:
                return None
            normalized = normalize_variants_signoffs(good, target_lang=target_lang)
            if check_language and any_language_mismatch(normalized, target_lang):
                return None
            a = a.model_copy(update={"payload": a.payload.model_copy(update={"body_variants": normalized})})
        out.append(a)
    return out


def _has_reply(actions: list[Action]) -> bool:
    return any(a.type is ActionType.reply_draft for a in actions)


def _acceptable(
    actions: list[Action],
    needs_reply: bool,
    ledger: str = "",
    claims: list[str] | None = None,
    *,
    target_lang: str | None = None,
    check_language: bool = False,
) -> list[Action] | None:
    """The usable proposal; None when a reply is generic, untrue, wrong-language, or missing although needed."""
    kept = _keep_usable(actions, ledger, claims, target_lang=target_lang, check_language=check_language)
    return None if kept is None or (needs_reply and not _has_reply(kept)) else kept


def _rank(action: Action) -> int:
    return _CARRIED.index(action.type) if action.type in _CARRIED else len(_CARRIED)


def _owed(first: list[Action], retry: list[Action]) -> list[Action]:
    """What the retry dropped and Harjot must still see: the first escalation, and the notes of an attempt that gave
    no reply (they may say why replying is wrong)."""
    out: list[Action] = []
    if not any(a.type is ActionType.escalate for a in retry):
        out += [a for a in first if a.type is ActionType.escalate][:1]
    if not _has_reply(first):
        said = [a.payload for a in retry]
        out += [a for a in first if a.type is ActionType.notify_owner and a.payload not in said]
    return out


def _carrying(kept: list[Action], first: list[Action]) -> list[Action]:
    """A good retry plus what it dropped; the reply is never cut to make room."""
    owed = _owed(first, kept)
    if not owed:
        return kept
    return sorted([*owed, *kept], key=lambda a: (a.type is not ActionType.reply_draft, _rank(a)))[:4]


def _without_reply(loaded: Loaded, first: list[Action], retry: list[Action]) -> list[Action]:
    """Both attempts failed: what else was proposed, plus a notice saying why there is no draft. With nothing sent,
    no change of case state is offered."""
    generic = _has_reply(first) or _has_reply(retry)
    log.info("pipeline.proposer_generic" if generic else "pipeline.proposer_no_reply", case_id=str(loaded.ctx.case_id))
    others = [a for a in retry if a.type not in (ActionType.reply_draft, ActionType.update_case_state)]
    others += _owed(first, others)
    text, why = (NO_USABLE_DRAFT, "Draft rejected as generic") if generic else (NO_REPLY_DRAFTED, NO_REPLY_RATIONALE)
    return [*sorted(others, key=_rank)[:3], _notice(loaded.ctx.case_id, text, why)]


def _optional(actions: list[Action], ledger: str = "", *, target_lang: str | None = None) -> list[Action]:
    """A draft nobody asked for: a real reply is kept with its proposal, otherwise only an escalation. No retry and no
    notice, so thanks and FYI mail never turns into a card that says no draft could be made."""
    kept = _keep_usable(actions, ledger, target_lang=target_lang)
    if kept is not None and _has_reply(kept):
        return kept
    return [a for a in actions if a.type is ActionType.escalate][:1]


def _retried(
    engine: Engine,
    settings: Settings,
    loaded: Loaded,
    first: list[Action],
    claims: list[str],
    *,
    wrong_lang: bool = False,
) -> list[Action]:
    """One more attempt, told what was wrong with the first."""
    if not _has_reply(first):
        feedback = NO_REPLY_FEEDBACK
    elif wrong_lang:
        feedback = language_feedback(loaded.ctx.reply_language)
    elif claims:
        feedback = _claims_feedback(claims)
    else:
        feedback = QUALITY_FEEDBACK
    return _run_proposer(engine, settings, loaded.retry(feedback))


def _drafted(engine: Engine, settings: Settings, loaded: Loaded) -> list[Action]:
    """The proposal, held to the drafting standard: one retry with feedback, then no reply at all. A message that
    needs an answer is not done until it has a reply draft."""
    actions = _run_proposer(engine, settings, loaded)
    if loaded.ctx.mode != "reply":
        return actions
    und = loaded.ctx.understanding
    target_lang = None if loaded.ctx.guided else loaded.ctx.reply_language
    if not (und.requires_reply or und.suspicious.flag or loaded.ctx.guided):
        return _optional(actions, loaded.ledger, target_lang=target_lang)
    needs_reply = und.requires_reply and not und.suspicious.flag
    claims: list[str] = []
    check_lang = bool(target_lang) and needs_reply
    if (
        kept := _acceptable(
            actions, needs_reply, loaded.ledger, claims, target_lang=target_lang, check_language=check_lang
        )
    ) is not None:
        return kept
    wrong_lang = bool(
        check_lang
        and any(
            isinstance(a.payload, ReplyDraftPayload) and any_language_mismatch(a.payload.body_variants, target_lang)
            for a in actions
        )
    )
    try:
        retry = _retried(engine, settings, loaded, actions, claims, wrong_lang=wrong_lang)
    except AgentFailedError:
        carried = sorted((a for a in actions if a.type in _CARRIED), key=_rank)
        if not carried:
            raise
        log.warning("pipeline.proposer_failed", case_id=str(loaded.ctx.case_id))
        return [*carried[:3], *_fallback(loaded.ctx.case_id)]
    if (
        kept := _acceptable(retry, needs_reply, loaded.ledger, target_lang=target_lang, check_language=False)
    ) is not None:
        return _carrying(kept, actions)
    return _without_reply(loaded, actions, retry)


def _propose(engine: Engine, settings: Settings, loaded: Loaded) -> list[Action]:
    try:
        return _drafted(engine, settings, loaded)
    except AgentFailedError:
        log.warning("pipeline.proposer_failed", case_id=str(loaded.ctx.case_id))
        return _fallback(loaded.ctx.case_id)


def rule_context(loaded: Loaded) -> RuleContext:
    contractors = frozenset(c.person_id for c in loaded.ctx.contractors)
    suspicious = loaded.ctx.understanding.suspicious.flag
    return RuleContext(
        paused=loaded.paused,
        suspicious=suspicious,
        contractor_ids=contractors,
        source_text=loaded.source,
        ledger_text=loaded.ledger,
        automated_sender=loaded.automated_sender,
    )


def guided_reply(engine: Engine, settings: Settings, loaded: Loaded) -> RuleDecision | None:
    """The proposer's first reply draft for an owner-requested redraft, with the rules' verdict (paused, suspicious,
    unverified link/account/phone); None when it proposed no usable reply, never a notice. A failed call raises
    AgentFailedError, or yields None when a first attempt had already raised something."""
    replies = [a for a in _drafted(engine, settings, loaded) if isinstance(a.payload, ReplyDraftPayload)]
    return apply_rules(replies[:1], rule_context(loaded))[0] if replies else None


def _trusted(action: Action, loaded: Loaded) -> Action:
    """Code owns the case, the version and the reply channel; the model only proposes content."""
    update: dict[str, object] = {"case_id": loaded.ctx.case_id, "draft_version": 1}
    if isinstance(action.payload, ReplyDraftPayload):
        update["payload"] = action.payload.model_copy(update={"channel": loaded.ctx.channel})
    return action.model_copy(update=update)


def _prepare(
    engine: Engine,
    message_id: UUID,
    *,
    replay: bool = True,
    embedder: TextEmbedder | None = None,
    force_reply: bool = False,
) -> Loaded | ProposeResult:
    """The proposer context of a message; with `replay`, a message that already has actions returns those instead."""
    with Session(engine) as session:
        msg = session.get(MessageRow, message_id)
        und = (
            session.scalar(
                select(UnderstandingRow).where(
                    UnderstandingRow.company_id == msg.company_id, UnderstandingRow.message_id == message_id
                )
            )
            if msg
            else None
        )
        if msg is None or und is None or (is_owner_authored(msg) and not force_reply):
            return ProposeResult()  # nothing understood, or Harjot's own mail: there is nobody to write to
        done = existing(session, msg.company_id, message_id) if replay else None
        if done is not None:
            return done
        case_id = case_repo.case_of_message(session, msg.company_id, message_id)
        if case_id is None:
            return ProposeResult()
        case = case_repo.get_case(session, msg.company_id, case_id)
        understanding = Understanding.model_validate(with_defaults(und.body))
        automated = msg.channel is Channel.gmail and (
            is_automated_sender(msg.sender_identity, msg.meta)
            or is_bounce_message(msg.sender_identity, meta=msg.meta)
            or is_ooo_message(meta=msg.meta)
        )
        if automated and not force_reply:
            return ProposeResult()
        wanted = force_reply or wants_draft(understanding, msg.sender_identity, msg.channel, meta=msg.meta)
        if not wanted and not understanding.suspicious.flag:
            return ProposeResult()  # nothing to answer: no proposal, no draft, no model call (suspicious mail stays)
        if force_reply and not understanding.requires_reply:
            understanding = understanding.model_copy(update={"requires_reply": True})
        return load(session, msg, case, understanding, embedder)


def load_message(
    engine: Engine,
    message_id: UUID,
    embedder: TextEmbedder | None = None,
    *,
    force_reply: bool = False,
) -> Loaded | None:
    """The proposer context even when the message was proposed before (owner-requested redraft); None when there is
    nothing to answer (no understanding, no case, no reply needed, or Harjot's own mail)."""
    loaded = _prepare(engine, message_id, replay=False, embedder=embedder, force_reply=force_reply)
    return loaded if isinstance(loaded, Loaded) else None


def propose_for_message(
    engine: Engine, settings: Settings, message_id: UUID, *, guidance: str | None = None, key: str | None = None
) -> ProposeResult:
    """`guidance`/`key` only for an owner-requested first draft (see the module docstring)."""
    loaded = _prepare(engine, message_id, embedder=build_embedder(settings))
    if isinstance(loaded, ProposeResult):
        return loaded
    loaded = loaded.guided(guidance) if guidance else loaded
    actions = _propose(engine, settings, loaded)
    with Session(engine) as session, session.begin():
        lock_message(session, message_id)
        done = existing(session, loaded.company_id, message_id)  # a concurrent run (pipe:/requeue) finished first
        if done is not None:
            return done
        return persist(session, loaded, message_id, actions, key, rule_context(loaded))
