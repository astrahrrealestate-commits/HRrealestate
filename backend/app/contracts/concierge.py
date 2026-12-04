"""Concierge plan: the Super Agent's structured output (spec §4). A plan is data; the executor validates every step."""

from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BeforeValidator, ConfigDict, Field

from app.contracts.common import Contract, max_len


class Intent(StrEnum):
    answer = "answer"
    list_tasks = "list_tasks"
    list_waiting = "list_waiting"
    case_status = "case_status"
    search_inbox = "search_inbox"
    briefing_now = "briefing_now"
    task_done = "task_done"
    task_snooze = "task_snooze"
    create_task = "create_task"
    pause = "pause"
    resume = "resume"
    draft_reply = "draft_reply"
    compose_mail = "compose_mail"
    show_drafts = "show_drafts"
    chase_now = "chase_now"
    reschedule_wait = "reschedule_wait"
    mark_received = "mark_received"
    file_document = "file_document"
    find_document = "find_document"
    read_document = "read_document"
    query_data = "query_data"
    open_view = "open_view"
    clarify = "clarify"
    # concierge/v8: once keyword pre-routers in the Super Agent, now planned steps
    remember = "remember"
    calendar = "calendar"
    rent_status = "rent_status"


class LookIn(StrEnum):
    """Where the research loop starts (concierge/v14)."""

    mail = "mail"  # emails, attachments and WhatsApp messages
    documents = "documents"  # leases, contracts and files
    records = "records"  # the database: units, leases, rent, people, tasks
    cases = "cases"
    calendar = "calendar"
    web = "web"  # public pages: laws, rules, prices


def _all_required(schema: dict[str, Any]) -> None:
    """Strict structured output wants every property listed as required, those parsed with a default too."""
    schema["required"] = list(schema["properties"])


def _none() -> None:
    return None


MAX_NAME = 80


def _trim_name(value: object) -> object:
    return value[:MAX_NAME] if isinstance(value, str) else value


def _trim_shown(value: object) -> object:
    return value[:3] if isinstance(value, list) else value


def _trim_ask_options(value: object) -> object:
    return [str(v)[:60] for v in value[:4]] if isinstance(value, list) else value


def _trim_list_cases(value: object) -> object:
    return value[:8] if isinstance(value, list) else value


Name = Annotated[str, BeforeValidator(_trim_name), max_len(MAX_NAME)]


class PlanStep(Contract):
    model_config = ConfigDict(frozen=True, extra="forbid", json_schema_extra=_all_required)

    intent: Intent
    case_id: UUID | None  # only for case_status, draft_reply, show_drafts, chase_now, open_view
    task_ref: Annotated[str, max_len(8)] | None  # 6-hex task ref
    # query, task title, clarify question, snooze like "2d", rule to remember, scheduling request
    text: Annotated[str, max_len(400)] | None
    view: (
        Literal[
            "inbox",
            "cases",
            "tasks",
            "approvals",
            "waiting",
            "money",
            "properties",
            "tenants",
            "contacts",
            "calendar",
            "documents",
            "reports",
            "knowledge",
        ]
        | None
    )
    # `calendar` steps: list, search, book or move visits, and who and where as the owner named them (case steps carry
    # `person`/`place` too, to check the case chosen). The
    # names are looked up in the company's own rows; ids and invitees never come from the model.
    calendar_action: Literal["show", "book", "search", "reschedule"] | None = Field(default_factory=_none)
    person: Name | None = Field(default_factory=_none)
    place: Name | None = Field(default_factory=_none)
    # concierge/v15: this step works on what an earlier step of the plan returned (that step's index), with `pick`
    # "latest" on the newest case it returned. Model output: only case ids found in the company's rows are handed on.
    uses_step: int | None = Field(default_factory=_none)
    pick: Literal["latest"] | None = Field(default_factory=_none)
    # `calendar`: the day (YYYY-MM-DD) and clock times (HH:MM, Amsterdam) the planner read from his message. For
    # `search` the day asked about, for `book` the visit, for `reschedule` the NEW time. Code validates them.
    on: Annotated[str, max_len(10)] | None = Field(default_factory=_none)
    at: Annotated[str, max_len(5)] | None = Field(default_factory=_none)
    until: Annotated[str, max_len(5)] | None = Field(default_factory=_none)
    trade: Name | None = Field(default_factory=_none)  # `calendar`: a trade he named ("plumber") instead of a name


MAX_PLAN_STEPS = 4
MAX_REPLY = 4000
MAX_SHOWN = 3
MAX_ASK_OPTIONS = 4
MAX_LIST_CASES = 8


class ConciergePlan(Contract):
    model_config = ConfigDict(frozen=True, extra="forbid", json_schema_extra=_all_required)

    in_scope: bool  # False: out of scope or instruction-like; steps must then be empty
    steps: Annotated[list[PlanStep], Field(max_length=MAX_PLAN_STEPS)]
    # concierge/v3: the planner's own answer to a page/chat question (one model call). Untrusted model text: the
    # executor screens it (scope, redaction, cap) before Harjot sees it and never reads ids from it. Null for actions.
    reply: Annotated[str, max_len(MAX_REPLY)] | None
    # concierge/v6: up to 3 short follow-up pills for the Super Agent UI; empty when none fit.
    suggestions: Annotated[list[str], Field(default_factory=list, max_length=3)]
    # concierge/v7: an answer-only plan whose question needs a lookup beyond the prompt's blocks asks the executor for
    # the read-only research loop instead of a `reply`. Model output: honoured only beside read steps, see
    # `concierge_reply.prepare_plan`. Default false so plans stored by earlier prompt versions still validate.
    needs_research: Annotated[bool, Field(default_factory=bool)]  # no `default` keyword: strict schemas forbid it
    # concierge/v14: what the question needs and what the owner asked for, read from meaning by the planner instead of
    # matched from his words by code. Model output: ids are checked against the cases it was shown. All default to
    # "nothing" so plans stored by earlier versions still validate.
    look_in: list[LookIn] = Field(default_factory=list, max_length=6)  # empty: no preference
    deep: bool = Field(default_factory=bool)  # research that needs several lookups, not one or two
    show_cases: Annotated[list[UUID], BeforeValidator(_trim_shown)] = Field(
        default_factory=list, max_length=MAX_SHOWN
    )  # cases to show as cards
    not_matched: Annotated[list[Name], BeforeValidator(_trim_shown)] = Field(
        default_factory=list, max_length=MAX_SHOWN
    )  # named, not found
    channel: Literal["gmail", "whatsapp"] | None = Field(default_factory=_none)  # the channel he asked for
    draft_change: bool = Field(default_factory=bool)  # he said what a draft should say or how to change it
    to_contractor: bool = Field(default_factory=bool)  # the message he means goes to a contractor
    reply_all: bool = Field(default_factory=bool)
    content_earlier: bool = Field(default_factory=bool)  # what a mail should say was given in an earlier turn
    new_mail: bool = Field(default_factory=bool)  # a new mail, not a reply to an open thread
    uses_chat: bool = Field(default_factory=bool)  # the mail's content is what was said in this chat
    show_quotes: bool = Field(default_factory=bool)  # he wants to see the latest contractor quotes as cards
    ask_options: Annotated[list[str], BeforeValidator(_trim_ask_options)] = Field(
        default_factory=list, max_length=MAX_ASK_OPTIONS
    )  # short clickable pills when asking Harjot to pick a category or next path
    list_cases: Annotated[list[UUID], BeforeValidator(_trim_list_cases)] = Field(
        default_factory=list, max_length=MAX_LIST_CASES
    )  # verified case ids to link directly as clickable thread/ticket buttons
