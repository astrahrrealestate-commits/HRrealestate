"""A document answer's quotes carry the Drive link of their file, so the dashboard can offer "Open in Google Drive"."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from app.contracts import Intent, PlanStep
from app.pipeline import concierge_documents as cd
from app.pipeline.concierge_base import Ctx

DOC_ID = uuid4()


def _answer() -> SimpleNamespace:
    quote = SimpleNamespace(document_id=DOC_ID, title="Lease", text="Notice is one month.", pages=(2,))
    return SimpleNamespace(found=True, route="hybrid", data={}, quotes=[quote], text="One month.")


def _read(drive_ids: dict) -> dict:
    session = MagicMock()
    session.__enter__.return_value = session
    session.execute.return_value.all.return_value = list(drive_ids.items())
    ctx = Ctx(MagicMock(), MagicMock(), uuid4(), MagicMock(), "what is the notice period?")
    step = PlanStep(intent=Intent.read_document, case_id=None, task_ref=None, text=None, view=None)
    with (
        patch.object(cd, "answer_from_documents", return_value=_answer()),
        patch.object(cd, "Session", return_value=session),
    ):
        result = cd.read_document(ctx, step)
    assert result.data is not None
    return result.data


def test_a_quote_carries_the_drive_link_of_its_file() -> None:
    (quote,) = _read({DOC_ID: "abc123"})["quotes"]
    assert quote["drive_url"] == "https://drive.google.com/file/d/abc123/view"


def test_a_file_not_in_drive_has_no_link() -> None:
    (quote,) = _read({})["quotes"]
    assert quote["drive_url"] is None


def test_the_file_lookup_is_company_scoped() -> None:
    session = MagicMock()
    session.__enter__.return_value = session
    session.execute.return_value.all.return_value = []
    ctx = Ctx(MagicMock(), MagicMock(), uuid4(), MagicMock(), "q")
    step = PlanStep(intent=Intent.read_document, case_id=None, task_ref=None, text=None, view=None)
    with (
        patch.object(cd, "answer_from_documents", return_value=_answer()),
        patch.object(cd, "Session", return_value=session),
    ):
        cd.read_document(ctx, step)
    assert "company_id" in str(session.execute.call_args.args[0])
