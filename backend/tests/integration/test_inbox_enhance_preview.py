"""Integration tests for non-destructive Enhance preview, commit, and Undo (Bug 30)."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.deps import get_engine
from app.api.v1.auth import Principal, require_session
from app.contracts import ActionType, CaseState, Category, Channel, Direction, Entities, Urgency
from app.core.ids import new_id
from app.core.settings import Settings
from app.db.enums import ActionStatus, ApprovalStatus, LinkMethod
from app.db.models import (
    ActionRevision,
    ActionRow,
    Approval,
    Case,
    CaseLink,
    Company,
    MessageRow,
    RawEvent,
    UnderstandingRow,
)
from app.main import create_app


def _seed_pending_thread(engine: Engine) -> tuple[UUID, UUID, UUID, UUID]:
    with Session(engine) as session, session.begin():
        company_id = new_id()
        case_id = new_id()
        msg_id = new_id()
        action_id = new_id()
        approval_id = new_id()

        session.add(Company(id=company_id, name="HR Real Estate", timezone="Europe/Amsterdam"))
        session.flush()
        session.add(
            Case(
                id=case_id,
                company_id=company_id,
                state=CaseState.open,
                category=Category.maintenance,
                urgency=Urgency.normal,
                summary="Leaky tap reported by tenant.",
            )
        )
        raw = RawEvent(company_id=company_id, provider=Channel.gmail, provider_msg_id=f"raw-{uuid4()}", payload={})
        session.add(raw)
        session.flush()
        session.add(
            MessageRow(
                id=msg_id,
                company_id=company_id,
                raw_event_id=raw.id,
                channel=Channel.gmail,
                direction=Direction.inbound,
                sender_identity="tenant@example.nl",
                text="Hi, the kitchen tap is dripping since yesterday. Could someone take a look?",
                sent_at=datetime.now(UTC),
                provider_msg_id=f"msg-{uuid4()}",
                meta={"subject": "Kitchen tap leak"},
            )
        )
        session.flush()
        session.add(
            CaseLink(id=new_id(), company_id=company_id, case_id=case_id, message_id=msg_id, method=LinkMethod.thread)
        )
        session.add(
            UnderstandingRow(
                id=new_id(),
                company_id=company_id,
                message_id=msg_id,
                category=Category.maintenance,
                urgency=Urgency.normal,
                body={
                    "category": "maintenance",
                    "intent": "Report dripping kitchen tap",
                    "urgency": "normal",
                    "requires_reply": True,
                    "entities": Entities.none().model_dump(),
                    "suspicious": {"flag": False, "reason": None},
                    "confidence": 0.95,
                    "prompt_version": "understanding/v8",
                },
                prompt_version="understanding/v8",
            )
        )
        session.add(
            ActionRow(
                id=action_id,
                company_id=company_id,
                case_id=case_id,
                type=ActionType.reply_draft,
                payload={
                    "kind": "reply_draft",
                    "channel": "gmail",
                    "subject": "Re: Kitchen tap leak",
                    "body_variants": ["Original draft 1.\n\nBest regards,\nHarjot Singh", "Original draft 2."],
                    "commitments": [],
                },
                rationale="Initial draft",
                context_ref=[msg_id],
                draft_version=1,
                status=ActionStatus.pending_approval,
            )
        )
        session.flush()
        session.add(
            Approval(
                id=approval_id,
                company_id=company_id,
                action_id=action_id,
                draft_version=1,
                status=ApprovalStatus.pending,
            )
        )
        return company_id, case_id, action_id, approval_id


def _client(engine: Engine, settings: Settings, company_id: UUID) -> TestClient:
    app = create_app(settings=settings, engine=engine)
    app.dependency_overrides[get_engine] = lambda: engine
    app.dependency_overrides[require_session] = lambda: Principal(
        company_id=company_id, owner_id=new_id(), email="harjot@estateos.nl"
    )
    return TestClient(app)


def test_enhance_preview_commit_and_undo_lifecycle(migrated_engine: Engine, test_settings: Settings) -> None:
    company_id, case_id, action_id, approval_id = _seed_pending_thread(migrated_engine)
    client = _client(migrated_engine, test_settings, company_id)
    headers = {"X-EstateOS-Client": "dashboard"}

    # 1. Preview enhance must NOT mutate saved pending draft or expire approval.
    preview_res = client.post(
        f"/api/inbox/threads/{case_id}/enhance",
        json={
            "instruction": "Shorter",
            "current_text": "Original draft 1.\n\nBest regards,\nHarjot Singh",
            "preview": True,
        },
        headers=headers,
    )
    assert preview_res.status_code == 200, preview_res.text
    preview_data = preview_res.json()
    assert preview_data["ok"] is True
    assert preview_data["preview"] is True
    assert preview_data["variants"]

    with Session(migrated_engine) as s:
        live_action = s.get_one(ActionRow, action_id)
        live_approval = s.get_one(Approval, approval_id)
        assert live_action.draft_version == 1
        assert live_action.payload["body_variants"][0].startswith("Original draft 1.")
        assert live_approval.status is ApprovalStatus.pending

    # 2. Explicit Keep saves revision v2 AND snapshots v1 baseline.
    commit_res = client.post(
        f"/api/inbox/threads/{case_id}/enhance/commit",
        json={"variants": ["Kept enhanced v2.", "Alt v2."], "commitments": ["Plumber on Monday"]},
        headers=headers,
    )
    assert commit_res.status_code == 200, commit_res.text
    commit_data = commit_res.json()
    assert commit_data["draftVersion"] == 2
    assert commit_data["variants"] == ["Kept enhanced v2.", "Alt v2."]

    with Session(migrated_engine) as s:
        live_action = s.get_one(ActionRow, action_id)
        assert live_action.draft_version == 2
        assert live_action.payload["body_variants"] == ["Kept enhanced v2.", "Alt v2."]
        revs = s.scalars(select(ActionRevision).where(ActionRevision.action_id == action_id)).all()
        assert len(revs) >= 2

    # 3. Undo restores original v1 text on v3.
    undo_res = client.post(f"/api/inbox/threads/{case_id}/enhance/undo", headers=headers)
    assert undo_res.status_code == 200, undo_res.text
    undo_data = undo_res.json()
    assert undo_data["draftVersion"] == 3
    assert undo_data["variants"][0].startswith("Original draft 1.")

    with Session(migrated_engine) as s:
        live_action = s.get_one(ActionRow, action_id)
        assert live_action.draft_version == 3
        assert live_action.payload["body_variants"][0].startswith("Original draft 1.")
