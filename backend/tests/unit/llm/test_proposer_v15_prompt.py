"""proposer/v15: v14 with fuller, crisper drafts (the user, 2026-11-29: drafts are good but only 1-2 lines)."""

from app.contracts import PromptRef
from app.llm.agents.proposer import DOSSIER_PROMPTS, PROPOSER_V15, ROLE_AWARE_PROMPTS, proposer_spec
from app.llm.prompts import load_prompt
from tests.unit.llm.test_proposer_v6_prompt import _ctx


def _v(version: str) -> str:
    return load_prompt(PromptRef(name="proposer", version=version)).text


def _section(text: str, heading: str) -> str:
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def test_v15_keeps_v14s_standard_safety_and_commitment_rules() -> None:
    v14, v15 = _v("v14"), _v("v15")
    parts = ("## Sole Ownership Authority", "## Drafting standard", "## Safety rule", "## Attachments",
             "## When to negotiate", "## Commitments & Open-Obligation Pairing", "## Output",
             "## Rules")  # fmt: skip
    for part in parts:
        assert _section(v15, part) == _section(v14, part), part


def test_v15_replaces_the_one_line_rule_with_a_full_but_crisp_reply() -> None:
    v15 = _v("v15")
    assert "1-line rule" not in v15
    assert "1–2 line reply" not in v15
    assert "## Length and clarity" in v15
    assert "4 to 8 sentences" in v15
    assert "2 to 4 sentences" in v15
    assert "When the data supports less, write less" in " ".join(v15.split())


def test_v15_is_the_production_dossier_prompt() -> None:
    assert PROPOSER_V15.prompt.key == "proposer/v15"
    assert "v15" in DOSSIER_PROMPTS
    assert "v15" in ROLE_AWARE_PROMPTS
    assert proposer_spec(_ctx()) is PROPOSER_V15
