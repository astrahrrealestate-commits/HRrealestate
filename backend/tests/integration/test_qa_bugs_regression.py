"""End-to-end Postgres regression tests covering QA bugs 8-31."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.agent.property_scope import property_scope
from app.api.dashboard.routes import get_pulse_metrics
from app.api.inbox.listing import stats_counts
from app.api.inbox.routes import _build_live_threads
from app.api.inbox.thread_facts import load_thread_facts
from app.api.v1.auth import Principal
from app.context.persona import DEFAULT_NAME, get_persona_row
from app.contracts import ActionType, Category, Channel, Direction, Entities, Urgency
from app.core.ids import new_id
from app.core.settings import Settings
from app.db.enums import DocumentStatus, LinkMethod, PersonKind, TurnStatus
from app.db.models import (
    ActionRow,
    AgentConversation,
    AgentTurn,
    AttachmentRow,
    Case,
    CaseLink,
    ChannelAccount,
    Company,
    DocumentRow,
    Lease,
    LeaseParty,
    MessageRow,
    OwnerAccount,
    OwnerPersona,
    Person,
    RawEvent,
    Translation,
    UnderstandingRow,
    Unit,
)
from app.llm import fakes
from app.llm.agents.proposer import PROPOSER_V18, proposer_spec
from app.pipeline import documents, propose, read_turns
from app.pipeline.propose import load_message
from app.pipeline.understand import understand_message
from app.storage.drive import MemoryDrive
from app.storage.local import LocalStorage
from app.translation.ports import Translator
from app.translation.service import cached_translations, source_hash, translate_cached

pytestmark = pytest.mark.integration
T0 = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)


def test_bug_08_turn_ordering_prefers_question_before_same_timestamp_answer(migrated_engine: Engine) -> None:
    company_id = new_id()
    owner_id = new_id()
    conv_id = new_id()
    u_turn_id = new_id()
    a_turn_id = new_id()
    with Session(migrated_engine) as s, s.begin():
        s.add(Company(id=company_id, name="QA Co", timezone="Europe/Amsterdam"))
        s.flush()
        s.add(
            OwnerAccount(
                id=owner_id,
                company_id=company_id,
                display_name="Harjot Singh",
                whatsapp_e164="+31600000001",
                email=f"harjot-{uuid4().hex[:6]}@hr.nl",
            )
        )
        s.flush()
        s.add(AgentConversation(id=conv_id, company_id=company_id, owner_id=owner_id, title="QA Chat"))
        s.flush()
        s.add_all(
            [
                AgentTurn(
                    id=u_turn_id,
                    company_id=company_id,
                    conversation_id=conv_id,
                    text="Hoeveel panden zijn leeg?",
                    answer=None,
                    status=TurnStatus.done,
                    created_at=T0,
                ),
                AgentTurn(
                    id=a_turn_id,
                    company_id=company_id,
                    conversation_id=conv_id,
                    text="",
                    answer="Er staan 10 panden leeg.",
                    status=TurnStatus.done,
                    created_at=T0,
                ),
            ]
        )

    with Session(migrated_engine) as s:
        rows = read_turns.conversation_turns(s, company_id, owner_id, conv_id)
    assert rows is not None
    assert [r.id for r in rows] == [u_turn_id, a_turn_id]


def test_bug_14_and_15_occupancy_and_unknown_street_number(migrated_engine: Engine) -> None:
    today = datetime.now(UTC).date()
    company_id = new_id()
    owner_id = new_id()
    owner_email = f"own-{uuid4().hex[:6]}@hr.nl"
    with Session(migrated_engine) as s, s.begin():
        s.add(Company(id=company_id, name="Occupancy Co", timezone="Europe/Amsterdam"))
        s.flush()
        s.add(
            OwnerAccount(
                id=owner_id,
                company_id=company_id,
                display_name="Harjot Singh",
                whatsapp_e164="+31600000002",
                email=owner_email,
            )
        )
        u_occ = Unit(
            id=new_id(), company_id=company_id, label="Prinsengracht 10", address="Prinsengracht 10", valid_from=today
        )
        u_vac = Unit(
            id=new_id(), company_id=company_id, label="Keizersgracht 20", address="Keizersgracht 20", valid_from=today
        )
        u_deleted = Unit(
            id=new_id(),
            company_id=company_id,
            label="Old Deleted Unit",
            address="Old 1",
            valid_from=today - timedelta(days=60),
            valid_to=today - timedelta(days=1),
        )
        u_future = Unit(id=new_id(), company_id=company_id, label="Damrak 5", address="Damrak 5", valid_from=today)
        tenant = Person(
            id=new_id(), company_id=company_id, kind=PersonKind.tenant, display_name="Jan Jansen", valid_from=today
        )
        s.add_all([u_occ, u_vac, u_deleted, u_future, tenant])
        s.flush()
        l_active = Lease(
            id=new_id(), company_id=company_id, unit_id=u_occ.id, valid_from=today - timedelta(days=30), valid_to=None
        )
        l_deleted = Lease(
            id=new_id(),
            company_id=company_id,
            unit_id=u_deleted.id,
            valid_from=today - timedelta(days=30),
            valid_to=None,
        )
        l_future = Lease(
            id=new_id(),
            company_id=company_id,
            unit_id=u_future.id,
            valid_from=today + timedelta(days=10),
            valid_to=None,
        )
        s.add_all([l_active, l_deleted, l_future])
        s.flush()
        s.add(LeaseParty(id=new_id(), company_id=company_id, lease_id=l_active.id, person_id=tenant.id, role="tenant"))

    summary = get_pulse_metrics(engine=migrated_engine, principal=Principal(company_id, owner_id, owner_email))
    assert summary.occupiedUnits == 1
    assert summary.totalUnits == 3

    scope_unknown = property_scope("Show tickets for Prinsengracht 999", [("Prinsengracht 10", "Prinsengracht 10")], ())
    assert scope_unknown.kind == "unknown"
    scope_known = property_scope("Show tickets for Prinsengracht 10", [("Prinsengracht 10", "Prinsengracht 10")], ())
    assert scope_known.kind == "scoped"


def test_bug_17_mock_persona_normalized_to_harjot_singh(migrated_engine: Engine) -> None:
    company_id = new_id()
    with Session(migrated_engine) as s, s.begin():
        s.add(Company(id=company_id, name="Persona Co", timezone="Europe/Amsterdam"))
        s.flush()
        s.add(
            OwnerPersona(
                id=new_id(),
                company_id=company_id,
                name="Harjot (mock persona)",
                content="Old legacy mock content",
                version=3,
                is_default=True,
            )
        )
    with Session(migrated_engine) as s, s.begin():
        row = get_persona_row(s, company_id)
        assert row.name == DEFAULT_NAME


def test_bugs_21_22_23_24_27_28_29_inbox_and_pipeline_invariants(
    migrated_engine: Engine, test_settings: Settings, tmp_path: Path
) -> None:
    owner_addr = f"harjot-{uuid4().hex[:6]}@hrrealestate.nl"
    mailbox_addr = f"info-{uuid4().hex[:6]}@hrrealestate.nl"
    company_id = new_id()
    c_bounce_id = new_id()
    m_bounce_id = new_id()
    m_bounce_fresh_id = new_id()
    c_owner_id = new_id()
    att_second_id = new_id()

    with Session(migrated_engine) as s, s.begin():
        s.add(Company(id=company_id, name="Inbox Co", timezone="Europe/Amsterdam"))
        s.flush()
        s.add_all(
            [
                OwnerAccount(
                    id=new_id(),
                    company_id=company_id,
                    display_name="Harjot Singh",
                    whatsapp_e164="+31600000003",
                    email=owner_addr,
                ),
                ChannelAccount(id=new_id(), company_id=company_id, channel=Channel.gmail, address=mailbox_addr),
            ]
        )
        r_bounce = RawEvent(
            company_id=company_id, provider=Channel.gmail, provider_msg_id=f"raw-bounce-{uuid4()}", payload={}
        )
        r_bounce_fresh = RawEvent(
            company_id=company_id, provider=Channel.gmail, provider_msg_id=f"raw-bounce2-{uuid4()}", payload={}
        )
        r1 = RawEvent(company_id=company_id, provider=Channel.gmail, provider_msg_id=f"raw-bm1-{uuid4()}", payload={})
        r2 = RawEvent(company_id=company_id, provider=Channel.gmail, provider_msg_id=f"raw-bm2-{uuid4()}", payload={})
        s.add_all(
            [
                Case(
                    id=c_bounce_id,
                    company_id=company_id,
                    category=Category.maintenance,
                    urgency=Urgency.high,
                    summary="Bounce",
                ),
                Case(
                    id=c_owner_id,
                    company_id=company_id,
                    category=Category.business,
                    urgency=Urgency.normal,
                    summary="Bouwmaat",
                ),
                r_bounce,
                r_bounce_fresh,
                r1,
                r2,
            ]
        )
        s.flush()

        m_ext_id = new_id()
        m_own_id = new_id()
        s.add_all(
            [
                MessageRow(
                    id=m_bounce_id,
                    company_id=company_id,
                    raw_event_id=r_bounce.id,
                    channel=Channel.gmail,
                    provider_msg_id=r_bounce.provider_msg_id,
                    thread_ref=f"thr-bounce-{uuid4()}",
                    sender_identity="mailer-daemon@googlemail.com",
                    direction=Direction.inbound,
                    sent_at=T0,
                    text="Delivery Status Notification (Failure)",
                    meta={"subject": "Mail delivery failed: returning message to sender", "is_dsn": True},
                ),
                MessageRow(
                    id=m_bounce_fresh_id,
                    company_id=company_id,
                    raw_event_id=r_bounce_fresh.id,
                    channel=Channel.gmail,
                    provider_msg_id=r_bounce_fresh.provider_msg_id,
                    thread_ref=f"thr-bounce2-{uuid4()}",
                    sender_identity="mailer-daemon@googlemail.com",
                    direction=Direction.inbound,
                    sent_at=T0,
                    text="Delivery Status Notification (Failure)",
                    meta={"subject": "Undelivered Mail Returned to Sender", "is_dsn": True},
                ),
                MessageRow(
                    id=m_ext_id,
                    company_id=company_id,
                    raw_event_id=r1.id,
                    channel=Channel.gmail,
                    provider_msg_id=r1.provider_msg_id,
                    thread_ref=f"thr-bm-{uuid4()}",
                    sender_identity="facturen@bouwmaat.nl",
                    direction=Direction.inbound,
                    sent_at=T0,
                    text="Uw bouwmaat factuur",
                    meta={"subject": "Factuur Bouwmaat"},
                ),
                MessageRow(
                    id=m_own_id,
                    company_id=company_id,
                    raw_event_id=r2.id,
                    channel=Channel.gmail,
                    provider_msg_id=r2.provider_msg_id,
                    thread_ref=f"thr-bm-reply-{uuid4()}",
                    sender_identity=owner_addr,
                    direction=Direction.inbound,
                    sent_at=T0 + timedelta(minutes=10),
                    text="Akkoord, verwerkt.",
                    meta={"subject": "Re: Factuur Bouwmaat"},
                ),
            ]
        )
        s.flush()
        s.add_all(
            [
                CaseLink(
                    id=new_id(),
                    company_id=company_id,
                    case_id=c_bounce_id,
                    message_id=m_bounce_id,
                    method=LinkMethod.thread,
                ),
                UnderstandingRow(
                    id=new_id(),
                    company_id=company_id,
                    message_id=m_bounce_id,
                    category=Category.maintenance,
                    urgency=Urgency.high,
                    body={"requires_reply": True, "sender_role": "business"},
                    prompt_version="understanding/v7",
                ),
                ActionRow(
                    id=new_id(),
                    company_id=company_id,
                    case_id=c_bounce_id,
                    type=ActionType.notify_owner,
                    payload={"kind": "notify_owner", "text": "Notice"},
                    rationale="Notice",
                    context_ref=[m_bounce_id],
                    draft_version=1,
                ),
                AttachmentRow(
                    id=new_id(),
                    company_id=company_id,
                    message_id=m_bounce_id,
                    filename="logo.png",
                    mime_type="image/png",
                    size_bytes=25000,
                    s3_key="att/logo.png",
                    sha256="a" * 64,
                    is_inline=True,
                ),
                CaseLink(
                    id=new_id(),
                    company_id=company_id,
                    case_id=c_owner_id,
                    message_id=m_ext_id,
                    method=LinkMethod.thread,
                ),
                CaseLink(
                    id=new_id(),
                    company_id=company_id,
                    case_id=c_owner_id,
                    message_id=m_own_id,
                    method=LinkMethod.thread,
                ),
            ]
        )

        dup_sha = "b" * 64
        att_dup_id = new_id()
        s.add_all(
            [
                AttachmentRow(
                    id=att_dup_id,
                    company_id=company_id,
                    message_id=m_ext_id,
                    filename="invoice1.pdf",
                    mime_type="application/pdf",
                    size_bytes=5000,
                    s3_key="att/inv1.pdf",
                    sha256=dup_sha,
                    is_inline=False,
                ),
                AttachmentRow(
                    id=att_second_id,
                    company_id=company_id,
                    message_id=m_ext_id,
                    filename="invoice1_copy.pdf",
                    mime_type="application/pdf",
                    size_bytes=5000,
                    s3_key="att/inv1_copy.pdf",
                    sha256=dup_sha,
                    is_inline=False,
                ),
            ]
        )
        s.flush()
        s.add(
            DocumentRow(
                id=new_id(),
                company_id=company_id,
                attachment_id=att_dup_id,
                doc_type="invoice",
                title="Factuur Bouwmaat",
                file_name="2026-11-20_invoice_bouwmaat.pdf",
                confidence=0.95,
                status=DocumentStatus.filed,
            )
        )

    fake_settings = test_settings.model_copy(update={"llm_model": "fake"})
    understand_message(migrated_engine, fake_settings, m_bounce_fresh_id)
    with Session(migrated_engine) as s:
        und_row = s.scalar(select(UnderstandingRow).where(UnderstandingRow.message_id == m_bounce_fresh_id))
        assert und_row is not None
        assert und_row.category is Category.administration
        assert und_row.urgency is Urgency.low
        assert und_row.body["requires_reply"] is False
    prop_out = propose.propose_for_message(migrated_engine, fake_settings, m_bounce_id)
    assert prop_out.approval_ids == []

    storage = LocalStorage(tmp_path)
    storage.put("att/inv1_copy.pdf", b"%PDF-1.4 fake", "application/pdf")
    doc_status = documents.file_document(
        migrated_engine, fake_settings, storage, MemoryDrive(), company_id, att_second_id
    )
    assert doc_status is DocumentStatus.skipped

    with Session(migrated_engine) as s:
        threads = {t["caseId"]: t for t in _build_live_threads(s, company_id, include_html=False)}
        facts = {str(f.case_id): f for f in load_thread_facts(s, company_id)}
        counts = stats_counts(s, company_id)

        t_bounce = threads[str(c_bounce_id)]
        assert t_bounce["status"] == "fyi"
        assert facts[str(c_bounce_id)].status == "fyi"
        assert t_bounce["attachments"] == []

        t_bm = threads[str(c_owner_id)]
        assert t_bm["status"] == "approved"
        assert facts[str(c_owner_id)].status == "approved"
        assert t_bm["sender"]["contact"] == "facturen@bouwmaat.nl"
        assert t_bm["unit"] == ""
        assert t_bm["sender"]["organization"] == "bouwmaat.nl"
        assert counts["needsYouCount"] == 0


def test_bug_25_and_26_english_proposer_retries_wrong_language_and_fixes_signoff(
    migrated_engine: Engine, test_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_settings = test_settings.model_copy(update={"llm_model": "fake"})
    today = T0.date()
    company_id = new_id()
    case_id = new_id()
    msg_id = new_id()
    with Session(migrated_engine) as s, s.begin():
        s.add(Company(id=company_id, name="Lang Co", timezone="Europe/Amsterdam"))
        s.flush()
        person_id = new_id()
        s.add(
            Person(
                id=person_id,
                company_id=company_id,
                kind=PersonKind.tenant,
                display_name="Sai Kumar",
                valid_from=today,
            )
        )
        s.add(
            Case(
                id=case_id,
                company_id=company_id,
                primary_person_id=person_id,
                category=Category.maintenance,
                urgency=Urgency.normal,
                summary="Window lock broken",
            )
        )
        raw = RawEvent(company_id=company_id, provider=Channel.gmail, provider_msg_id=f"raw-en-{uuid4()}", payload={})
        s.add(raw)
        s.flush()
        s.add(
            MessageRow(
                id=msg_id,
                company_id=company_id,
                raw_event_id=raw.id,
                person_id=person_id,
                channel=Channel.gmail,
                provider_msg_id=raw.provider_msg_id,
                thread_ref=f"thr-en-{uuid4()}",
                sender_identity="sai@example.com",
                direction=Direction.inbound,
                sent_at=T0,
                text=(
                    "Hi Harjot, the balcony window handle is broken and will not close properly. Can you send someone?"
                ),
                meta={"subject": "Broken balcony window handle"},
            )
        )
        s.flush()
        s.add_all(
            [
                CaseLink(
                    id=new_id(), company_id=company_id, case_id=case_id, message_id=msg_id, method=LinkMethod.thread
                ),
                UnderstandingRow(
                    id=new_id(),
                    company_id=company_id,
                    message_id=msg_id,
                    category=Category.maintenance,
                    urgency=Urgency.normal,
                    body={
                        "category": "maintenance",
                        "intent": "Window handle repair request",
                        "urgency": "normal",
                        "requires_reply": True,
                        "entities": Entities.none().model_dump(),
                        "suspicious": {"flag": False, "reason": None},
                        "confidence": 0.95,
                        "sender_role": "tenant",
                        "prompt_version": "understanding/v8",
                    },
                    prompt_version="understanding/v8",
                ),
            ]
        )

    loaded = load_message(migrated_engine, msg_id)
    assert loaded is not None
    assert loaded.ctx.reply_language == "en"
    assert proposer_spec(loaded.ctx) is PROPOSER_V18

    seen_prompts: list[str] = []

    def scripted(prompt: str) -> dict[str, object]:
        seen_prompts.append(prompt)
        if len(seen_prompts) == 1:
            variants = [
                "Beste Sai, ik stuur deze week nog een monteur langs voor het raam bij de balkondeur.",
                "Beste Sai, kunt u een foto sturen van het raam zodat wij de juiste monteur sturen?",
            ]
        else:
            variants = [
                "Dear Sai,\n\nCould you let us know which hours you are available this week for a technician to "
                "inspect "
                "the balcony window handle?\n\nMet vriendelijke groet,\nHarjot Singh",
                "Dear Sai,\n\nWe will inspect the broken balcony window handle promptly once you share photos and "
                "available windows.\n\nMet vriendelijke groet,\nHarjot Singh",
            ]
        return {
            "actions": [
                {
                    "type": "reply_draft",
                    "case_id": str(case_id),
                    "rationale": "English reply requested",
                    "payload": {
                        "kind": "reply_draft",
                        "channel": "gmail",
                        "subject": "Re: Broken balcony window handle",
                        "body_variants": variants,
                        "commitments": [],
                    },
                    "context_ref": [],
                    "draft_version": 1,
                }
            ]
        }

    monkeypatch.setattr(fakes, "fake_proposer", scripted)
    propose.propose_for_message(migrated_engine, fake_settings, msg_id)

    assert len(seen_prompts) == 2
    assert "Language mismatch:" in seen_prompts[1]
    with Session(migrated_engine) as s:
        act = s.scalars(
            select(ActionRow).where(ActionRow.case_id == case_id, ActionRow.type == ActionType.reply_draft)
        ).one()
        for variant in act.payload["body_variants"]:
            assert "Met vriendelijke groet" not in variant
            assert "Best regards,\nHarjot Singh" in variant


def test_bug_31_translation_normalizes_live_and_legacy_cached_lieve_sai(migrated_engine: Engine) -> None:
    class _LieveTranslator(Translator):
        engine = "opus-mt-en-nl"

        def translate(self, texts: list[str]) -> list[str]:
            return [
                t.replace("Dear Sai,", "Lieve Sai,").replace("Best regards,", "Met vriendelijke groet,") for t in texts
            ]

    company_id = new_id()
    legacy_src = "Dear Sai,\n\nThank you for your payment of the invoice today."
    with Session(migrated_engine) as s, s.begin():
        s.add(Company(id=company_id, name="Trans Co", timezone="Europe/Amsterdam"))
        s.flush()
        s.add(
            Translation(
                id=new_id(),
                company_id=company_id,
                source_hash=source_hash(legacy_src),
                source_lang="en",
                target_lang="nl",
                text_translated="Lieve Sai,\n\nBedankt voor uw betaling van de factuur vandaag.",
                engine="opus-mt-en-nl",
            )
        )

    cached = cached_translations(migrated_engine, company_id, [legacy_src], target="nl")
    assert cached[source_hash(legacy_src)].startswith("Beste Sai,")

    live_src = "Dear Sai,\n\nCould you please send the meter reading for your apartment today?\n\nBest regards,\nHarjot"
    live_res = translate_cached(migrated_engine, _LieveTranslator(), company_id, live_src, target="nl")
    assert live_res is not None
    assert live_res.text.startswith("Beste Sai,")
    assert "Lieve Sai" not in live_res.text
