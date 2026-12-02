"""proposer/v18: v17 that strictly matches counterparty reply language and sign-off."""

from dataclasses import replace

from app.llm.agents.proposer import DOSSIER_PROMPTS, PROPOSER_V18, ROLE_AWARE_PROMPTS, proposer_prompt, proposer_spec
from tests.unit.llm.test_proposer_v6_prompt import _ctx
from tests.unit.llm.test_proposer_v16_prompt import _section, _v


def test_v18_is_the_production_dossier_prompt_and_keeps_safety_rules() -> None:
    assert PROPOSER_V18.prompt.key == "proposer/v18"
    assert "v18" in DOSSIER_PROMPTS
    assert "v18" in ROLE_AWARE_PROMPTS
    assert proposer_spec(_ctx()) is PROPOSER_V18

    v17, v18 = _v("v17"), _v("v18")
    for part in (
        "## Sole Ownership Authority",
        "## Drafting standard",
        "## Answer first, ask last",
        "## Close it now",
        "## How old the message is",
        "## Attachments",
        "## When to negotiate",
        "## Safety rule",
        "## Commitments & Open-Obligation Pairing",
    ):
        assert _section(v18, part) == _section(v17, part), part


def test_v18_requires_reply_language_and_matched_signoff() -> None:
    v18 = _v("v18")
    assert "Best regards" in v18
    assert "reply_language" in v18
    assert 'never "Met vriendelijke groet"'.lower() in v18.lower() or 'never "Met vriendelijke groet"' in v18


def test_reply_language_reaches_v18_case_block_only() -> None:
    ctx = replace(_ctx(), dossier=("<current_message>Hello</current_message>",), reply_language="en")
    assert "reply_language: en\n" in proposer_prompt(ctx, "v18").split("</case>", 1)[0]
    assert "reply_language:" not in proposer_prompt(ctx, "v17").split("</case>", 1)[0]
