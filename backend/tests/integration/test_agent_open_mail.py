"""Astra is asked from the Inbox with a mail open: the facts built from that request must be enough to answer about it:
who wrote it, its subject, what is attached and what it says past the first paragraphs."""

from uuid import UUID

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.api.agent.routes import AskAgentRequest, _resolve_request_page
from app.contracts import Channel
from app.db.models import AttachmentRow, Company, MessageRow
from tests.integration.concierge_support import seed_case

pytestmark = pytest.mark.integration

LATE_DETAIL = "De monteur kan alleen donderdag na 14:00."
BODY = "Beste Harjot,\n" + "De ketel maakt lawaai. " * 60 + LATE_DETAIL


def _seed_mail(engine: Engine, company_id: UUID) -> UUID:
    case_id, _ = seed_case(engine, company_id, BODY)
    with Session(engine) as s, s.begin():
        msg = s.scalars(select(MessageRow).where(MessageRow.company_id == company_id)).one()
        msg.channel = Channel.gmail
        msg.sender_identity = "sanne@example.com"
        msg.meta = {"subject": "Ketel defect | Keizersgracht", "from_name": "Sanne de Vries"}
        pdf = AttachmentRow(
            company_id=company_id, message_id=msg.id, s3_key="k/offerte", mime_type="application/pdf",
            filename="offerte-ketel.pdf", size_bytes=10, sha256="0" * 64,
        )  # fmt: skip
        s.add(pdf)
    return case_id


def test_open_mail_facts_hold_sender_subject_files_and_the_whole_text(
    migrated_engine: Engine, committed_company: Company
) -> None:
    case_id = _seed_mail(migrated_engine, committed_company.id)
    request = AskAgentRequest(query="what does this mail say?", case_id=str(case_id))
    with Session(migrated_engine) as s:
        facts, open_case_id = _resolve_request_page(s, committed_company.id, request)
    assert open_case_id == case_id
    [line] = [x for x in facts.splitlines() if x.startswith("  msg ")]
    assert "| from Sanne de Vries <sanne@example.com> |" in line
    assert "| subject Ketel defect / Keizersgracht |" in line
    assert "| files offerte-ketel.pdf |" in line
    assert line.endswith(LATE_DETAIL)


def test_another_companys_mail_is_never_shown(migrated_engine: Engine, committed_company: Company) -> None:
    case_id = _seed_mail(migrated_engine, committed_company.id)
    request = AskAgentRequest(query="what does this mail say?", case_id=str(case_id))
    with Session(migrated_engine) as s:
        facts, open_case_id = _resolve_request_page(s, UUID(int=1), request)
    assert open_case_id is None
    assert "Sanne" not in facts
    assert "offerte-ketel" not in facts
