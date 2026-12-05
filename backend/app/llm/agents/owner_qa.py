"""Owner Q&A agent (preview of #10 Super Agent): read-only answers about open cases and tasks. No tools.

On a dashboard page (the Super Agent's `answer` step) the prompt adds the escaped `<page_facts>` (authoritative) and
`<page_snapshot>` (unverified) blocks and uses prompt v3; without a page the prompt and spec (v2) are unchanged.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from uuid import UUID

from app.contracts import OwnerAnswer, PromptRef
from app.llm.calls import AgentSpec
from app.llm.page_blocks import PagePrompt, page_blocks
from app.llm.prompts import LoadedPrompt
from app.llm.render import data_block

FALLBACK_ANSWER = "Sorry, I could not answer that right now. Try `tasks` or `waiting`, or ask again later."


REFUSAL_ANSWER = "I only answer questions about your cases and tasks. Try `tasks` or `waiting`, or send `help`."


def answer_text(answer: OwnerAnswer) -> str:
    """What Harjot sees: the model's answer only when the question was in scope; a fixed refusal otherwise."""
    return answer.answer if answer.in_scope else REFUSAL_ANSWER


@dataclass(frozen=True)
class CaseBrief:
    case_id: UUID
    label: str
    state: str
    urgency: str
    summary: str
    awaiting_reply: bool = False
    age_bucket: str | None = None


def _unchanged(output: OwnerAnswer, _loaded: LoadedPrompt) -> OwnerAnswer:
    return output


OWNER_QA = AgentSpec(
    name="owner_qa", prompt=PromptRef(name="owner_qa", version="v5"), output_type=OwnerAnswer, finalize=_unchanged
)
OWNER_QA_HISTORY = AgentSpec(  # v6: v5 plus the chat so far
    name="owner_qa", prompt=PromptRef(name="owner_qa", version="v6"), output_type=OwnerAnswer, finalize=_unchanged
)
OWNER_QA_PAGE_HISTORY = AgentSpec(  # v9: v8 plus warm conversational teammate tone
    name="owner_qa", prompt=PromptRef(name="owner_qa", version="v9"), output_type=OwnerAnswer, finalize=_unchanged
)
OWNER_QA_PAGE = AgentSpec(  # v4: page rules + match Harjot's message language
    name="owner_qa", prompt=PromptRef(name="owner_qa", version="v4"), output_type=OwnerAnswer, finalize=_unchanged
)

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
# Server-built fact lines only (page_facts.facts_text): stored text sits on indented lines and cannot match these.
_PAGE_CASE_LINES = re.compile(
    rf"^open case: ({_UUID}) \|"
    rf"|^open (?:thread|approval): [^\n]* \| case ({_UUID})$"
    rf"|^- case ({_UUID}) \|"
    rf"|^- approval {_UUID} \| \w+ \| \w+ \| case ({_UUID})$",
    re.M,
)


def owner_qa_spec(page: PagePrompt, *, history: bool = False) -> AgentSpec[OwnerAnswer]:
    """v4 when a page is present, else v5 (v2 plus the language rule: WhatsApp/Chat and page-less turns). A turn that
    carries the chat so far uses the same prompt plus the rule that explains `<history>` (v7, v6)."""
    if history:
        return OWNER_QA_PAGE_HISTORY if page.present else OWNER_QA_HISTORY
    return OWNER_QA_PAGE if page.present else OWNER_QA


def owner_qa_prompt(
    question: str,
    cases: Sequence[CaseBrief],
    open_tasks: Sequence[str],
    *,
    page_facts_text: str = "",
    snapshot: str = "",
    filters: str = "",
    history: Sequence[str] = (),
    current: str = "",
) -> str:
    """Data, then the page blocks and the chat so far (only when non-empty), then the question. Without either it is
    byte-identical to the v2-era prompt. `current` is the message being answered: the dashboard also sends it as the
    last history line, where it is dropped."""
    lines = [
        f"case: {c.case_id} | {c.label} | {c.state} | {c.urgency}\n  {' '.join(c.summary.split())[:400]}" for c in cases
    ]
    tasks = [f"task: {t}" for t in open_tasks]
    data = "\n".join([*lines, *tasks]) or "no open cases or tasks"
    page = page_blocks(page_facts_text, snapshot, filters)
    chat = _chat_block(history, current or question)
    return "\n".join([data_block("data", data), *page, *chat, data_block("message", question)])


HISTORY_LINES = 6
HISTORY_LINE_CHARS = 600


def _chat_block(history: Sequence[str], current: str) -> list[str]:
    """The newest few earlier turns, each clipped; the message being answered is not an earlier turn."""
    said = " ".join(current.split())
    lines = [" ".join(raw.split()) for raw in history]
    lines = [line[:HISTORY_LINE_CHARS] for line in lines if line and line.partition(":")[2].strip() != said]
    return [data_block("history", "\n".join(lines[-HISTORY_LINES:]))] if lines else []


def page_case_ids(page_facts_text: str) -> set[UUID]:
    """Case ids on the server-built fact lines (the open case, the open thread's or approval's case, visible case and
    approval rows). These were resolved company-scoped; ids in stored text or the snapshot never count."""
    return {UUID(next(g for g in m.groups() if g)) for m in _PAGE_CASE_LINES.finditer(page_facts_text)}


def accept_refs(answer: OwnerAnswer, cases: Sequence[CaseBrief], page_ids: Collection[UUID] = ()) -> OwnerAnswer:
    """Only case ids the model was shown as company data: the brief's cases and the page's resolved case ids."""
    known = {c.case_id for c in cases} | set(page_ids)
    return answer.model_copy(update={"case_refs": [r for r in answer.case_refs if r in known]})
