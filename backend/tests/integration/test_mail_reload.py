"""Mailbox reload: reingest, run_history, settle, draft_open and Drive deduplication (M13 T2)."""

from datetime import timedelta
from email.message import EmailMessage
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.channels.gmail.fake import FakeMailbox, MemoryMailboxStore
from app.channels.whatsapp.media import FakeWhatsAppMedia
from app.contracts import ActionType, CaseState, Channel, Direction
from app.core.settings import Settings
from app.core.workflow_names import HISTORY_QUEUE
from app.db.enums import ActionStatus, ApprovalStatus, DocumentStatus, MessageIndexStatus, PipelineStatus
from app.db.models import (
    ActionRevision,
    ActionRow,
    Approval,
    AttachmentRow,
    Case,
    Company,
    DocumentRow,
    MessageIndexState,
    MessageRow,
    RawEvent,
)
from app.ingestion.process import IngestDeps
from app.llm import fakes
from app.pipeline import work_repo
from app.pipeline.case_repo import expire_card
from app.pipeline.documents import file_document
from app.pipeline.propose import propose_for_message
from app.storage.drive import CONTENT_PROPERTY, MemoryDrive, content_value
from app.storage.memory import MemoryStorage
from app.workflows.mail_draft_open import SkipReason, draft_open
from app.workflows.mail_draft_replace import replace_older
from app.workflows.mail_reload import (
    HistoryNotDoneError,
    history_status,
    index_sent_history,
    reingest,
    run_history,
    settle_history,
)
from tests.integration.reload_support import HARJOT, MAILBOX, NOW, case, connect, mail, person, understanding_body

pytestmark = pytest.mark.integration


def _raw_email(sender: str, subject: str, body: str, msg_id: str) -> bytes:
    em = EmailMessage()
    em["From"] = sender
    em["To"] = MAILBOX
    em["Subject"] = subject
    em["Message-ID"] = msg_id
    em.set_content(body)
    return em.as_bytes()


class RecordingEnqueuer:
    def __init__(self) -> None:
        self.calls: list[tuple[dict[str, Any], tuple[Any, ...]]] = []

    def enqueue_in_transaction(self, _conn: Any, options: dict[str, Any], *args: Any) -> None:
        self.calls.append((dict(options), args))


def _deps(engine: Engine, mailbox: FakeMailbox, enqueuer: RecordingEnqueuer) -> IngestDeps:
    return IngestDeps(
        engine=engine,
        storage=MemoryStorage(),
        whatsapp_media=lambda _p: FakeWhatsAppMedia({}),
        gmail_mailbox=lambda _a: mailbox,
        enqueuer=enqueuer,
        gmail_topic="t",
    )


def _no_prepare(_engine: Engine, _settings: Settings, _message_id: UUID) -> None:
    return None


def test_reingest_records_held_history_events(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    store = MemoryMailboxStore()
    mailbox = FakeMailbox(MAILBOX, store)
    for days_ago in (120, 80, 40, 10, 1):
        gid = mailbox.add_message(_raw_email("sanne@reload.test", "Mail", f"Dag {days_ago}", f"<{days_ago}@r.test>"),
                                  labels=["INBOX"])  # fmt: skip
        store.update(gid, lambda rec, _h, d=days_ago: rec.__setitem__(
            "internalDate", str(int((NOW - timedelta(days=d)).timestamp() * 1000))
        ))  # fmt: skip
    enq = RecordingEnqueuer()
    recorded = reingest(_deps(migrated_engine, mailbox, enq), MAILBOX, days=90)
    assert recorded == 4
    assert len(enq.calls) == 4
    assert all(opts["queue_name"] == HISTORY_QUEUE for opts, _ in enq.calls)
    with Session(migrated_engine) as s:
        rows = list(s.scalars(select(RawEvent).where(RawEvent.company_id == cid)).all())
        assert len(rows) == 4
        assert all(r.payload.get("history") is True for r in rows)


def test_reingest_twice_records_each_mail_once(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    mailbox = FakeMailbox(MAILBOX, MemoryMailboxStore())
    mailbox.add_message(_raw_email("sanne@reload.test", "Mail", "Hallo", "<once@r.test>"), labels=["INBOX"])
    enq = RecordingEnqueuer()
    deps = _deps(migrated_engine, mailbox, enq)
    assert reingest(deps, MAILBOX, days=90) == 1
    assert reingest(deps, MAILBOX, days=90) == 0
    with Session(migrated_engine) as s:
        assert s.scalar(select(func.count(RawEvent.id)).where(RawEvent.company_id == cid)) == 1


def test_run_history_enqueues_oldest_first(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    m_mid = mail(migrated_engine, cid, at=NOW - timedelta(days=10), status=PipelineStatus.held)
    m_new = mail(migrated_engine, cid, at=NOW - timedelta(days=2), status=PipelineStatus.held)
    m_old = mail(migrated_engine, cid, at=NOW - timedelta(days=25), status=PipelineStatus.held)
    enq = RecordingEnqueuer()
    assert run_history(migrated_engine, enq, MAILBOX) == 3
    assert [args[0] for _, args in enq.calls] == [str(m_old.message_id), str(m_mid.message_id), str(m_new.message_id)]
    with Session(migrated_engine) as s:
        statuses = set(s.scalars(select(MessageRow.pipeline_status).where(MessageRow.company_id == cid)).all())
        assert statuses == {PipelineStatus.pending}


def test_settle_resolves_idle_history_cases_only(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    p = person(migrated_engine, cid)
    c_idle = case(migrated_engine, cid, p)
    c_recent = case(migrated_engine, cid, p)
    c_waiting = case(migrated_engine, cid, p)
    c_wa = case(migrated_engine, cid, p)
    mail(migrated_engine, cid, case_id=c_idle, thread="t1", at=NOW - timedelta(days=20), meta={"history": True})
    mail(migrated_engine, cid, case_id=c_recent, thread="t2", at=NOW - timedelta(days=3), meta={"history": True})
    mail(migrated_engine, cid, case_id=c_waiting, thread="t3", at=NOW - timedelta(days=20), meta={"history": True})
    mail(migrated_engine, cid, case_id=c_wa, channel=Channel.whatsapp, thread="+3161", at=NOW - timedelta(days=20))
    with Session(migrated_engine) as s, s.begin():
        work_repo.open_wait(s, cid, c_waiting, p, about="Wacht", expected_by=NOW)

    assert settle_history(migrated_engine, MAILBOX, idle_days=14) == 1
    with Session(migrated_engine) as s:
        assert s.get(Case, c_idle).state is CaseState.resolved  # type: ignore[union-attr]
        assert s.get(Case, c_recent).state is CaseState.open  # type: ignore[union-attr]
        assert s.get(Case, c_waiting).state is CaseState.open  # type: ignore[union-attr]
        assert s.get(Case, c_wa).state is CaseState.open  # type: ignore[union-attr]


def test_draft_open_drafts_only_the_newest_unanswered_mail_of_open_cases(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    p = person(migrated_engine, cid)
    c_open = case(migrated_engine, cid, p)
    c_answered = case(migrated_engine, cid, p)
    mail(
        migrated_engine,
        cid,
        person_id=p,
        case_id=c_open,
        thread="to-1",
        at=NOW - timedelta(days=5),
        text="Eerste vraag over mijn cv-ketel.",
        understood=understanding_body(),
    )
    newest = mail(
        migrated_engine,
        cid,
        person_id=p,
        case_id=c_open,
        thread="to-1",
        at=NOW - timedelta(days=2),
        text="De monteur is niet geweest, wanneer komt er nu iemand kijken?",
        understood=understanding_body(),
    )
    mail(
        migrated_engine,
        cid,
        person_id=p,
        case_id=c_answered,
        thread="to-2",
        at=NOW - timedelta(days=3),
        text="Vraag",
        understood=understanding_body(),
    )
    mail(
        migrated_engine,
        cid,
        person_id=p,
        case_id=c_answered,
        thread="to-2",
        at=NOW - timedelta(days=1),
        direction=Direction.outbound,
        text="Antwoord",
    )
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.drafted == (c_open,)
    assert (c_answered, SkipReason.answered) in report.skipped
    with Session(migrated_engine) as s:
        refs = list(s.scalars(select(ActionRow.context_ref).where(ActionRow.case_id == c_open)).all())
        assert refs == [[newest.message_id]]


def _older_draft_then_newer_mail(engine: Engine, cid: UUID, settings: Settings) -> tuple[UUID, UUID, UUID]:
    """(case, the draft for the first mail, the newer mail that has none)."""
    connect(engine, cid)
    p = person(engine, cid)
    c_id = case(engine, cid, p)
    first = mail(engine, cid, person_id=p, case_id=c_id, thread="od", at=NOW - timedelta(days=5),
                 text="Mijn cv-ketel doet het niet.", understood=understanding_body())  # fmt: skip
    propose_for_message(engine, settings, first.message_id)
    newest = mail(engine, cid, person_id=p, case_id=c_id, thread="od", at=NOW - timedelta(days=1),
                  text="Nu is er ook geen warm water, wie komt er?", understood=understanding_body())  # fmt: skip
    with Session(engine) as s:
        replies = select(ActionRow.id).where(ActionRow.case_id == c_id, ActionRow.type == ActionType.reply_draft)
        return c_id, s.scalars(replies).one(), newest.message_id


def _pending_replies(engine: Engine, case_id: UUID) -> list[list[UUID]]:
    with Session(engine) as s:
        return list(s.scalars(
            select(ActionRow.context_ref)
            .join(Approval, Approval.action_id == ActionRow.id)
            .where(ActionRow.case_id == case_id, ActionRow.type == ActionType.reply_draft,
                   Approval.status == ApprovalStatus.pending)
        ))  # fmt: skip


def test_draft_open_replaces_an_unedited_draft_for_an_older_mail(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    c_id, old, newest = _older_draft_then_newer_mail(migrated_engine, committed_company.id, test_settings)
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.drafted == (c_id,)
    assert _pending_replies(migrated_engine, c_id) == [[newest]]
    with Session(migrated_engine) as s:
        assert s.scalars(select(ActionRow.status).where(ActionRow.id == old)).one() is ActionStatus.superseded


@pytest.mark.parametrize("touched", [ApprovalStatus.edited, ApprovalStatus.approved])
def test_draft_open_leaves_a_draft_harjot_acted_on(
    touched: ApprovalStatus, test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    c_id, old, _ = _older_draft_then_newer_mail(migrated_engine, committed_company.id, test_settings)
    with Session(migrated_engine) as s, s.begin():
        s.scalars(select(Approval).where(Approval.action_id == old)).one().status = touched
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.skipped == ((c_id, SkipReason.draft_waiting),)


def test_draft_open_keeps_the_older_draft_when_the_newer_mail_gets_none(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company, monkeypatch: pytest.MonkeyPatch
) -> None:
    c_id, _, _ = _older_draft_then_newer_mail(migrated_engine, committed_company.id, test_settings)
    before = _pending_replies(migrated_engine, c_id)

    def escalate_only(prompt: str) -> dict[str, object]:
        case_id = prompt.split("case_id: ", 1)[1].split("\n", 1)[0]
        return {"actions": [{"type": "escalate", "case_id": case_id, "rationale": "r", "context_ref": [],
                             "draft_version": 1, "payload": {"kind": "escalate", "reason": "Lek"}}]}  # fmt: skip

    monkeypatch.setattr(fakes, "fake_proposer", escalate_only)
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.skipped == ((c_id, SkipReason.no_draft),)
    assert _pending_replies(migrated_engine, c_id) == before


def _waiting_draft(engine: Engine, cid: UUID, case_id: UUID, refs: list[UUID]) -> UUID:
    with Session(engine) as s, s.begin():
        row = ActionRow(
            company_id=cid, case_id=case_id, type=ActionType.reply_draft, rationale="r", context_ref=refs,
            payload={"kind": "reply_draft", "channel": "gmail", "subject": None, "body_variants": ["a", "b"]},
            draft_version=1, status=ActionStatus.pending_approval,
        )  # fmt: skip
        s.add(row)
        s.flush()
        s.add(Approval(company_id=cid, action_id=row.id, draft_version=1, status=ApprovalStatus.pending))
        return row.id


def _status(engine: Engine, action_id: UUID) -> ActionStatus:
    with Session(engine) as s:
        return s.scalars(select(ActionRow.status).where(ActionRow.id == action_id)).one()


def test_draft_open_leaves_drafts_that_do_not_answer_an_earlier_mail_of_the_same_conversation(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    c_id, old, _ = _older_draft_then_newer_mail(migrated_engine, cid, test_settings)
    other = mail(migrated_engine, cid, case_id=c_id, thread="contractor", sender="jan@bouw.test",
                 at=NOW - timedelta(days=3), text="Offerte volgt.")  # fmt: skip
    chaser = _waiting_draft(migrated_engine, cid, c_id, [])
    contractor = _waiting_draft(migrated_engine, cid, c_id, [other.message_id])
    draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert _status(migrated_engine, old) is ActionStatus.superseded
    assert _status(migrated_engine, chaser) is ActionStatus.pending_approval
    assert _status(migrated_engine, contractor) is ActionStatus.pending_approval


def test_draft_open_leaves_a_draft_to_another_person_on_the_same_thread(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    c_id, _, _ = _older_draft_then_newer_mail(migrated_engine, cid, test_settings)
    other = mail(migrated_engine, cid, case_id=c_id, thread="od", sender="jan@bouw.test",
                 at=NOW - timedelta(days=3), text="Ik doe mee in deze mail.")  # fmt: skip
    to_other = _waiting_draft(migrated_engine, cid, c_id, [other.message_id])
    draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert _status(migrated_engine, to_other) is ActionStatus.pending_approval


def test_a_draft_for_a_later_mail_is_never_replaced(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    c_id, old, newest = _older_draft_then_newer_mail(migrated_engine, cid, test_settings)
    propose_for_message(migrated_engine, test_settings, newest)
    with Session(migrated_engine) as s, s.begin():
        first = s.scalars(select(ActionRow.context_ref).where(ActionRow.id == old)).one()[0]
        assert replace_older(s, cid, c_id, first)
    assert len(_pending_replies(migrated_engine, c_id)) == 2


def test_a_rerun_finishes_a_replacement_that_was_cut_short(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    c_id, _, newest = _older_draft_then_newer_mail(migrated_engine, committed_company.id, test_settings)
    propose_for_message(migrated_engine, test_settings, newest)
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.skipped == ((c_id, SkipReason.already_proposed),)
    assert _pending_replies(migrated_engine, c_id) == [[newest]]


def test_draft_open_leaves_a_draft_written_for_harjot_on_request(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    c_id, old, _ = _older_draft_then_newer_mail(migrated_engine, cid, test_settings)
    with Session(migrated_engine) as s, s.begin():
        s.add(ActionRevision(company_id=cid, action_id=old, draft_version=1, payload={}, edited_by="concierge:t"))
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.skipped == ((c_id, SkipReason.draft_waiting),)


def test_expiring_one_draft_version_leaves_a_later_one_waiting(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    c_id, old, _ = _older_draft_then_newer_mail(migrated_engine, cid, test_settings)
    with Session(migrated_engine) as s, s.begin():
        s.scalars(select(Approval).where(Approval.action_id == old)).one().draft_version = 2
    with Session(migrated_engine) as s, s.begin():
        expire_card(s, cid, old, draft_version=1)
    assert len(_pending_replies(migrated_engine, c_id)) == 1


def test_draft_open_drafts_an_urgent_mail_that_triage_saw_no_question_in(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    p = person(migrated_engine, cid)
    c_id = case(migrated_engine, cid, p)
    urgent = {**understanding_body(requires_reply=False), "urgency": "high"}
    mail(migrated_engine, cid, person_id=p, case_id=c_id, thread="u", at=NOW - timedelta(days=2),
         text="Laatste aanmaning: de factuur staat nog open.", understood=urgent)  # fmt: skip
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.drafted == (c_id,)


def test_draft_open_skips_a_case_harjot_answered_in_quoted_history(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    p = person(migrated_engine, cid)
    c_id = case(migrated_engine, cid, p)
    quoted_body = (
        "Dank voor je bericht.\n\n"
        f"Op 20 nov. 2026 om 10:00 schreef Harjot <{HARJOT}>:\n"
        "> De loodgieter komt vrijdag om 09:00."
    )
    mail(
        migrated_engine,
        cid,
        person_id=p,
        case_id=c_id,
        thread="t-q",
        at=NOW - timedelta(days=1),
        text=quoted_body,
        understood=understanding_body(requires_reply=False),
    )
    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    assert report.drafted == ()
    assert report.skipped == ((c_id, SkipReason.answered_in_quote),)


def test_draft_open_skips_cases_older_than_max_age(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    p = person(migrated_engine, cid)
    c_id = case(migrated_engine, cid, p)
    mail(
        migrated_engine,
        cid,
        person_id=p,
        case_id=c_id,
        thread="t-old",
        at=NOW - timedelta(days=20),
        understood=understanding_body(),
    )
    report = draft_open(migrated_engine, test_settings, MAILBOX, max_age_days=14, dry_run=False, prepare=_no_prepare)
    assert report.drafted == ()
    assert report.skipped == ((c_id, SkipReason.too_old),)


def test_draft_open_dry_run_writes_nothing(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    p = person(migrated_engine, cid)
    c_id = case(migrated_engine, cid, p)
    mail(
        migrated_engine,
        cid,
        person_id=p,
        case_id=c_id,
        thread="t-dry",
        at=NOW - timedelta(days=2),
        understood=understanding_body(),
    )
    called: list[UUID] = []

    def track(_e: Engine, _s: Settings, mid: UUID) -> None:
        called.append(mid)

    report = draft_open(migrated_engine, test_settings, MAILBOX, dry_run=True, prepare=track)
    assert report.drafted == (c_id,)
    assert called == []
    with Session(migrated_engine) as s:
        assert s.scalar(select(func.count(ActionRow.id)).where(ActionRow.company_id == cid)) == 0


def test_history_filing_does_not_duplicate_drive_files(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    connect(migrated_engine, cid)
    p = person(migrated_engine, cid)
    c_id = case(migrated_engine, cid, p)
    sha = "c" * 64
    drive = MemoryDrive()
    folder = drive.ensure_folder(("EstateOS", "Unsorted", "lease", "2026"))
    existing_id = drive.upload(
        "drive-existing-1",
        folder,
        "2026-11-01_lease_sanne_contract.pdf",
        "application/pdf",
        b"pdf-bytes",
        UUID("00000000-0000-0000-0000-000000000099"),
        properties={CONTENT_PROPERTY: content_value(cid, sha)},
    )
    storage = MemoryStorage()
    s3_key = f"{cid}/att.pdf"
    storage.put(s3_key, b"pdf-bytes", "application/pdf")
    m = mail(migrated_engine, cid, person_id=p, case_id=c_id, meta={"history": True})
    with Session(migrated_engine) as s, s.begin():
        att = AttachmentRow(
            company_id=cid,
            message_id=m.message_id,
            s3_key=s3_key,
            mime_type="application/pdf",
            size_bytes=9,
            sha256=sha,
            filename="huurcontract.pdf",
        )
        s.add(att)
        s.flush()
        att_id = att.id
    status = file_document(migrated_engine, test_settings, storage, drive, cid, att_id)
    assert status is DocumentStatus.filed
    assert len(drive.files) == 1
    with Session(migrated_engine) as s:
        row = s.scalar(select(DocumentRow).where(DocumentRow.attachment_id == att_id))
        assert row is not None
        assert row.drive_file_id == existing_id


def _unfinished_history(engine: Engine, cid: UUID) -> UUID:
    """A quiet open case, plus one reloaded mail the overnight run has not reached yet."""
    connect(engine, cid)
    p = person(engine, cid)
    quiet = case(engine, cid, p)
    old = NOW - timedelta(days=20)
    mail(engine, cid, person_id=p, case_id=quiet, thread="q1", at=old, meta={"history": True},
         understood=understanding_body())  # fmt: skip
    mail(engine, cid, thread="q2", at=old, meta={"history": True}, status=PipelineStatus.held)
    mail(engine, cid, thread="q3", at=old, meta={"history": True}, status=PipelineStatus.pending)
    return quiet


def test_settle_and_draft_open_wait_until_history_is_processed(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    """Settling or drafting while reloaded mail is still queued resolves or answers a case whose newer mail is still
    on its way: both refuse until the run is done, unless forced."""
    quiet = _unfinished_history(migrated_engine, committed_company.id)
    with pytest.raises(HistoryNotDoneError, match="2 reloaded messages"):
        settle_history(migrated_engine, MAILBOX, idle_days=14)
    with pytest.raises(HistoryNotDoneError):
        draft_open(migrated_engine, test_settings, MAILBOX, dry_run=False, prepare=_no_prepare)
    draft_open(migrated_engine, test_settings, MAILBOX, dry_run=True, prepare=_no_prepare)  # lists, never refuses
    with Session(migrated_engine) as s:
        assert s.get(Case, quiet).state is CaseState.open  # type: ignore[union-attr]
    assert settle_history(migrated_engine, MAILBOX, idle_days=14, force=True) == 1


def test_history_status_counts_the_reloaded_mail_by_pipeline_state(
    migrated_engine: Engine, committed_company: Company
) -> None:
    _unfinished_history(migrated_engine, committed_company.id)
    assert history_status(migrated_engine, MAILBOX) == {"held": 1, "pending": 1, "failed": 0, "done": 1}


def test_sent_only_threads_are_indexed_for_astra(
    test_settings: Settings, migrated_engine: Engine, committed_company: Company
) -> None:
    """A reloaded thread that holds only Harjot's own mail has no inbound mail for the history run to start from, so
    nothing would ever index what he wrote; a thread with a tenant's mail is left to that mail's run."""
    cid = committed_company.id
    connect(migrated_engine, cid)
    old = NOW - timedelta(days=10)
    promise = "Beste Bram, ik zorg dat de buren vrijdag een brief krijgen."
    alone = mail(migrated_engine, cid, direction=Direction.outbound, thread="sent-only", at=old, text=promise,
                 meta={"history": True})  # fmt: skip
    mail(migrated_engine, cid, thread="both", at=old, meta={"history": True}, status=PipelineStatus.held)
    paired = mail(migrated_engine, cid, direction=Direction.outbound, thread="both", at=old, meta={"history": True})
    assert index_sent_history(migrated_engine, test_settings, MAILBOX) == 1
    assert index_sent_history(migrated_engine, test_settings, MAILBOX) == 0  # a rerun indexes nothing twice
    with Session(migrated_engine) as s:
        states = dict(s.execute(select(MessageIndexState.message_id, MessageIndexState.status)).all())
    assert states.get(alone.message_id) is MessageIndexStatus.indexed
    assert paired.message_id not in states
