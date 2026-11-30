"""proposer/v17: v16 that knows how old the message is and what to do with a quoted ticket number."""

from datetime import date

from app.llm.agents.proposer import DOSSIER_PROMPTS, ROLE_AWARE_PROMPTS, proposer_prompt
from tests.unit.llm.test_proposer_v6_prompt import _ctx
from tests.unit.llm.test_proposer_v16_prompt import _section, _v


def test_v17_keeps_v16s_safety_commitment_and_output_rules() -> None:
    v16, v17 = _v("v16"), _v("v17")
    parts = ("## Sole Ownership Authority", "## Drafting standard", "## Answer first, ask last", "## Safety rule",
             "## When to negotiate", "## Length and clarity", "## Commitments & Open-Obligation Pairing",
             "## Output", "## Attachments\n")  # fmt: skip
    for part in parts:
        assert _section(v17, part) == _section(v16, part), part
    assert set(_section(v16, "## Rules").splitlines()) <= set(_section(v17, "## Rules").splitlines())


def test_v17_writes_for_today_not_for_the_day_the_mail_arrived() -> None:
    age = " ".join(_section(_v("v17"), "## How old the message is").split())
    assert "Never offer or confirm a day before `today`" in age
    assert "dated later than `<current_message>`" in age
    assert "ask whether it still applies" in age


def test_v17_never_confirms_a_ticket_that_is_not_this_conversations() -> None:
    rules = " ".join(_section(_v("v17"), "## Rules").split())
    assert "NOT FOUND" in rules
    assert "not linked to this conversation: do not confirm it" in rules


def test_dates_reach_the_case_block_of_a_dossier_prompt() -> None:
    from dataclasses import replace

    ctx = replace(_ctx(), dossier=("<current_message>x</current_message>",), today=date(2026, 11, 30),
                  received=date(2026, 8, 2))  # fmt: skip
    head = proposer_prompt(ctx, "v17").split("</case>", 1)[0]
    assert "today: 2026-11-30\nreceived: 2026-08-02\ndays_since_received: 120" in head
    assert "v17" in DOSSIER_PROMPTS
    assert "v17" in ROLE_AWARE_PROMPTS
