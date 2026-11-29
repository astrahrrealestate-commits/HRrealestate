"""Dashboard and inbox consistency: filters run over every thread, new mail is never hidden, waits close."""

from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.inbox.listing import stats_counts as inbox_stats_counts
from app.contracts import ActionType, CaseState, Category, Urgency, WaitingSide
from app.core.settings import Settings
from app.db.enums import ActionStatus, ApprovalStatus, PersonKind, WaitStatus
from app.db.models import ActionRow, Approval, Case, Company, WaitRow
from app.pipeline import followups, work_repo
from app.pipeline.link import link_message
from app.pipeline.next_actions import ActionViewer, BrixxAttentionLike, next_actions, waiting_split
from tests.integration.conftest import purge_company
from tests.integration.reload_support import NOW, case, mail, person, understanding_body

pytestmark = pytest.mark.integration
VIEWER = ActionViewer(money=True, inbox=True)


def _approval(
    engine: Engine,
    cid: UUID,
    case_id: UUID,
    *,
    status: ApprovalStatus = ApprovalStatus.approved,
    at=NOW,
) -> UUID:
    with Session(engine) as s, s.begin():
        done = status is ApprovalStatus.approved
        act = ActionRow(
            company_id=cid, case_id=case_id, type=ActionType.reply_draft, rationale="r", context_ref=[],
            status=ActionStatus.executed if done else ActionStatus.pending_approval,
            payload={"kind": "reply_draft", "channel": "gmail", "subject": None, "body_variants": ["Beste"]},
            created_at=at,
        )  # fmt: skip
        s.add(act)
        s.flush()
        row = Approval(company_id=cid, action_id=act.id, draft_version=1, status=status, created_at=at)
        s.add(row)
        s.flush()
        return row.id


def _thread(
    engine: Engine,
    cid: UUID,
    *,
    at=NOW,
    category: Category = Category.maintenance,
    urgency: Urgency = Urgency.normal,
    kind: PersonKind = PersonKind.tenant,
    state: CaseState = CaseState.open,
    requires_reply: bool = True,
    understood: bool = True,
) -> UUID:
    pid = person(engine, cid, kind=kind)
    case_id = case(engine, cid, pid, category)
    with Session(engine) as s, s.begin():
        row = s.get_one(Case, case_id)
        row.urgency, row.state = urgency, state
    mail(
        engine, cid, at=at, thread=f"t-{case_id}", person_id=pid, case_id=case_id,
        understood=understanding_body(requires_reply=requires_reply, category=category) if understood else None,
    )  # fmt: skip
    return case_id


def _follow_up(engine: Engine, cid: UUID, case_id: UUID, *, at, **understood: object) -> UUID:
    with Session(engine) as s:
        pid = s.get_one(Case, case_id).primary_person_id
    body = understanding_body() | understood
    return mail(engine, cid, at=at, thread=f"t-{case_id}", person_id=pid, case_id=case_id, understood=body).message_id


def _list(engine: Engine, cid: UUID, **query: object):
    from app.api.inbox.listing import ThreadQuery, list_threads

    with Session(engine) as s:
        return list_threads(s, cid, ThreadQuery(**query), now=NOW + timedelta(hours=1))


def _desk(engine: Engine, cid: UUID, category: Category = Category.maintenance, **kw: object):
    with Session(engine) as s:
        return next_actions(s, cid, category, VIEWER, now=NOW + timedelta(hours=1), **kw)


# --- inbox: filters, tabs and counts run over every thread ---------------------------------------------------------


def test_new_mail_after_an_approved_reply_needs_the_owner_again(
    migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW - timedelta(days=2))
    _approval(migrated_engine, cid, case_id, at=NOW - timedelta(days=2) + timedelta(minutes=5))
    _follow_up(migrated_engine, cid, case_id, at=NOW)

    page = _list(migrated_engine, cid, tab="needs_you")
    with Session(migrated_engine) as s:
        stats = inbox_stats_counts(s, cid)

    assert page.case_ids == [case_id]
    assert stats["needsYouCount"] == 1


def test_a_read_thread_turns_unread_when_new_mail_arrives(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW - timedelta(days=2))
    with Session(migrated_engine) as s, s.begin():
        s.get_one(Case, case_id).last_read_at = NOW - timedelta(days=1)
    assert _list(migrated_engine, cid, tab="unread").case_ids == []

    _follow_up(migrated_engine, cid, case_id, at=NOW)

    assert _list(migrated_engine, cid, tab="unread").case_ids == [case_id]


def test_tabs_and_filters_reach_threads_beyond_the_first_page(
    migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    old = _thread(
        migrated_engine, cid, at=NOW - timedelta(days=40), kind=PersonKind.contractor, category=Category.finance
    )
    for i in range(4):
        newer = _thread(migrated_engine, cid, at=NOW - timedelta(hours=i + 1))
        _approval(migrated_engine, cid, newer, at=NOW)

    needs = _list(migrated_engine, cid, tab="needs_you", limit=2)
    contractors = _list(migrated_engine, cid, who=("contractor",), limit=2)
    everything = _list(migrated_engine, cid, limit=2)

    assert (needs.case_ids, needs.total, needs.has_more) == ([old], 1, False)
    assert contractors.case_ids == [old]
    assert (everything.total, everything.has_more) == (5, True)
    assert everything.facets["who"] == {"contractor": 1, "tenant": 4}
    assert everything.facets["category"] == {"finance": 1, "maintenance": 4}
    assert everything.tab_counts["needs_you"] == 1


def test_several_options_of_one_filter_widen_and_other_filters_narrow(
    migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    leak = _thread(migrated_engine, cid, urgency=Urgency.emergency)
    rent = _thread(migrated_engine, cid, category=Category.finance, urgency=Urgency.high)
    _thread(migrated_engine, cid, category=Category.legal, urgency=Urgency.low)

    both = _list(migrated_engine, cid, category=("maintenance", "finance"), sort="priority")
    narrowed = _list(migrated_engine, cid, category=("maintenance", "finance"), urgency=("high",))

    assert both.case_ids == [leak, rent]
    assert narrowed.case_ids == [rent]
    assert narrowed.facets["urgency"] == {"emergency": 1, "high": 1}  # its own group never narrows a facet


def test_urgent_needs_you_count_ignores_answered_and_closed_threads(
    migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    _thread(migrated_engine, cid, urgency=Urgency.emergency)
    answered = _thread(migrated_engine, cid, urgency=Urgency.high)
    _approval(migrated_engine, cid, answered, at=NOW + timedelta(minutes=1))
    _thread(migrated_engine, cid, urgency=Urgency.high, state=CaseState.closed)

    with Session(migrated_engine) as s:
        stats = inbox_stats_counts(s, cid)

    assert stats["urgentNeedsYouCount"] == 1


# --- desk: nothing new is hidden, urgent and new come first ----------------------------------------------------------


def test_desk_shows_new_mail_on_a_case_already_replied_to(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW - timedelta(days=2))
    _approval(migrated_engine, cid, case_id, at=NOW - timedelta(days=2) + timedelta(minutes=5))
    assert _desk(migrated_engine, cid) == []

    _follow_up(migrated_engine, cid, case_id, at=NOW)

    [action] = _desk(migrated_engine, cid)
    assert (action.kind, action.case_id, action.is_read) == ("reply_needed", case_id, False)


def test_desk_shows_new_mail_that_could_not_be_read_by_the_model(
    migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, understood=False)

    assert [a.case_id for a in _desk(migrated_engine, cid)] == [case_id]


def test_a_far_future_date_does_not_outrank_a_new_message(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, category=Category.legal)
    lease = BrixxAttentionLike(
        id="l1", kind="lease", title="Lease ends", detail="Ends in 80 days", unit_label="U", party_name="P",
        urgent=False, age_days=80, href="/properties",
    )  # fmt: skip

    actions = _desk(migrated_engine, cid, Category.legal, brixx_items=[lease])

    assert [a.case_id for a in actions] == [case_id, None]
    assert actions[1].last_at is None  # a lease has an end date, not an activity date


def test_desk_marks_a_read_case_as_read(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid)
    with Session(migrated_engine) as s, s.begin():
        s.get_one(Case, case_id).last_read_at = NOW + timedelta(minutes=1)

    assert [a.is_read for a in _desk(migrated_engine, cid)] == [True]


# --- follow-up and chaser --------------------------------------------------------------------------------------------


def _waiting(engine: Engine, cid: UUID, *, due=NOW, status: WaitStatus = WaitStatus.waiting) -> tuple[UUID, UUID]:
    case_id = _thread(engine, cid, at=NOW - timedelta(days=5), state=CaseState.waiting_on_third_party)
    with Session(engine) as s, s.begin():
        pid = s.get_one(Case, case_id).primary_person_id
        wait_id = work_repo.open_wait(s, cid, case_id, pid, about="Foto", expected_by=due)
        row = s.get_one(WaitRow, wait_id)
        row.status, row.created_at = status, NOW - timedelta(days=5)
    return case_id, wait_id


def test_an_escalated_wait_stays_on_the_desk(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    case_id, _ = _waiting(migrated_engine, cid, status=WaitStatus.escalated)
    _approval(migrated_engine, cid, case_id, at=NOW - timedelta(days=4))

    [action] = _desk(migrated_engine, cid)

    assert (action.kind, action.case_id) == ("overdue_wait", case_id)


def _link(engine: Engine, settings: Settings, cid: UUID, case_id: UUID, **understood: object) -> None:
    """A new inbound mail on the case's own thread, through the real link stage."""
    with Session(engine) as s:
        pid = s.get_one(Case, case_id).primary_person_id
    sent = mail(
        engine, cid, at=NOW, thread=f"t-{case_id}", person_id=pid,
        understood=understanding_body() | understood,
    )  # fmt: skip
    link_message(engine, settings, sent.message_id)


def test_an_answer_closes_an_escalated_wait(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id, wait_id = _waiting(migrated_engine, cid, status=WaitStatus.escalated)

    _link(migrated_engine, test_settings, cid, case_id, waiting_side=WaitingSide.owner.value)

    with Session(migrated_engine) as s:
        assert s.get_one(WaitRow, wait_id).status is WaitStatus.received
        assert s.get_one(Case, case_id).state is CaseState.open
        us, other = waiting_split(s, cid, Category.maintenance, VIEWER)
    assert (us, other) == ([], [])


def test_a_question_back_ends_waiting_on_them_without_a_wait_row(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW - timedelta(days=5), state=CaseState.waiting_on_third_party)

    _link(migrated_engine, test_settings, cid, case_id, waiting_side=WaitingSide.owner.value)

    with Session(migrated_engine) as s:
        assert s.get_one(Case, case_id).state is CaseState.open


def test_an_answer_expires_the_chaser_still_waiting_for_approval(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id, wait_id = _waiting(migrated_engine, cid, due=NOW - timedelta(days=1))
    chaser = followups.handle_wait_due(migrated_engine, test_settings, cid, wait_id, step=0, now=NOW)
    assert chaser is not None

    with Session(migrated_engine) as s:
        pid = s.get_one(Case, case_id).primary_person_id
    later = mail(
        migrated_engine, cid, at=NOW + timedelta(hours=1), thread=f"t-{case_id}", person_id=pid,
        understood=understanding_body(requires_reply=False),
    )  # fmt: skip
    link_message(migrated_engine, test_settings, later.message_id)

    with Session(migrated_engine) as s:
        assert s.get_one(Approval, chaser).status is ApprovalStatus.expired


def test_a_second_chaser_replaces_the_one_never_approved(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    _, wait_id = _waiting(migrated_engine, cid, due=NOW - timedelta(days=1))
    first = followups.handle_wait_due(migrated_engine, test_settings, cid, wait_id, step=0, now=NOW)
    with Session(migrated_engine) as s:
        due = s.get_one(WaitRow, wait_id).expected_by
    second = followups.handle_wait_due(
        migrated_engine, test_settings, cid, wait_id, step=1, now=due + timedelta(minutes=1)
    )

    with Session(migrated_engine) as s:
        pending = s.scalars(
            select(Approval.id).where(Approval.company_id == cid, Approval.status == ApprovalStatus.pending)
        ).all()
    assert first != second
    assert list(pending) == [second]


# --- categories ------------------------------------------------------------------------------------------------------


def test_a_case_leaves_the_catch_all_category_when_later_mail_says_what_it_is(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW - timedelta(days=1), category=Category.administration)

    _link(migrated_engine, test_settings, cid, case_id, category=Category.maintenance.value)

    with Session(migrated_engine) as s:
        assert s.get_one(Case, case_id).category is Category.maintenance


def test_a_thank_you_never_moves_a_case_to_another_category(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW - timedelta(days=1), category=Category.legal)

    _link(
        migrated_engine, test_settings, cid, case_id,
        category=Category.business.value, requires_reply=False,
    )  # fmt: skip

    with Session(migrated_engine) as s:
        assert s.get_one(Case, case_id).category is Category.legal


# --- review findings -------------------------------------------------------------------------------------------------


def test_expiring_a_chaser_leaves_the_cases_other_pending_cards_alone(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id, wait_id = _waiting(migrated_engine, cid, due=NOW - timedelta(days=1))
    chaser = followups.handle_wait_due(migrated_engine, test_settings, cid, wait_id, step=0, now=NOW)
    other = _approval(migrated_engine, cid, case_id, status=ApprovalStatus.pending, at=NOW + timedelta(minutes=1))

    _link(migrated_engine, test_settings, cid, case_id, requires_reply=False)

    with Session(migrated_engine) as s:
        kept = s.get_one(Approval, other)
        assert s.get_one(Approval, chaser).status is ApprovalStatus.expired
        assert kept.status is ApprovalStatus.pending
        assert s.get_one(ActionRow, kept.action_id).status is ActionStatus.pending_approval


def test_flagged_mail_never_moves_a_case(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW - timedelta(days=1), category=Category.legal)

    _link(
        migrated_engine, test_settings, cid, case_id,
        category=Category.maintenance.value, suspicious={"flag": True, "reason": "injection"},
    )  # fmt: skip

    with Session(migrated_engine) as s:
        assert s.get_one(Case, case_id).category is Category.legal


def test_search_takes_the_text_literally(migrated_engine: Engine, committed_company: Company) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid)

    assert _list(migrated_engine, cid, search="lekt water").case_ids == [case_id]
    assert _list(migrated_engine, cid, search="lekt%water").case_ids == []


def test_another_company_never_appears_in_the_list_counts_or_search(
    migrated_engine: Engine, committed_company: Company
) -> None:
    cid = committed_company.id
    mine = _thread(migrated_engine, cid)
    with Session(migrated_engine, expire_on_commit=False) as s, s.begin():
        other = Company(name="Other BV")
        s.add(other)
    try:
        _thread(migrated_engine, other.id)

        page = _list(migrated_engine, cid, search="water")
        with Session(migrated_engine) as s:
            stats = inbox_stats_counts(s, cid)

        assert (page.case_ids, page.total, page.facets["category"]) == ([mine], 1, {"maintenance": 1})
        assert stats["allCount"] == 1
    finally:
        purge_company(migrated_engine, other.id)


def test_a_new_promised_date_expires_the_chaser_that_said_nothing_was_heard(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id, wait_id = _waiting(migrated_engine, cid, due=NOW - timedelta(days=1))
    chaser = followups.handle_wait_due(migrated_engine, test_settings, cid, wait_id, step=0, now=NOW)

    _link(
        migrated_engine, test_settings, cid, case_id,
        waiting_side=WaitingSide.third_party.value, requires_reply=False, expected_days=3,
    )  # fmt: skip

    with Session(migrated_engine) as s:
        assert s.get_one(Approval, chaser).status is ApprovalStatus.expired
        assert s.get_one(WaitRow, wait_id).chaser_action_id is None


def test_older_mail_processed_late_does_not_move_the_case_back(
    migrated_engine: Engine, committed_company: Company, test_settings: Settings
) -> None:
    cid = committed_company.id
    case_id = _thread(migrated_engine, cid, at=NOW + timedelta(hours=1), category=Category.legal)

    _link(migrated_engine, test_settings, cid, case_id, category=Category.maintenance.value)  # sent before it

    with Session(migrated_engine) as s:
        assert s.get_one(Case, case_id).category is Category.legal
