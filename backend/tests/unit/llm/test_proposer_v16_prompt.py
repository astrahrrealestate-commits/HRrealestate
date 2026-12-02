"""proposer/v16: v15 that settles routine matters at once, looks closer at big ones and shows it read the files (the
user, 2026-11-30). Pinned after a real-model eval, one run, no worse than v15 (ADR 0019)."""

from app.contracts import PromptRef
from app.llm.agents.proposer import DOSSIER_PROMPTS, PROPOSER_V16, PROPOSER_V18, ROLE_AWARE_PROMPTS, proposer_spec
from app.llm.prompts import load_prompt
from tests.unit.llm.test_proposer_v6_prompt import _ctx


def _v(version: str) -> str:
    return load_prompt(PromptRef(name="proposer", version=version)).text


def _section(text: str, heading: str) -> str:
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def test_v16_keeps_v15s_safety_commitment_and_output_rules() -> None:
    v15, v16 = _v("v15"), _v("v16")
    parts = ("## Sole Ownership Authority", "## Drafting standard", "## Answer first, ask last", "## Safety rule",
             "## When to negotiate", "## Length and clarity", "## Commitments & Open-Obligation Pairing", "## Output",
             "## Rules")  # fmt: skip
    for part in parts:
        assert _section(v16, part) == _section(v15, part), part


def test_v16_closes_only_what_is_routine() -> None:
    text = " ".join(_v("v16").split())
    assert "not everything may be closed" in text
    assert "**Close it now:**" in text
    assert "**Ask for the one thing missing:**" in text
    assert "**Look closer:**" in text
    assert "In doubt between closing and looking closer, look closer." in text
    assert "Closing never means inventing an outcome, promising money or a date, or accepting terms" in text


def test_v16_uses_the_attachments_and_claims_to_send_none() -> None:
    files = " ".join(_section(_v("v16"), "## Attachments\n").split())
    assert "show the file was read" in files
    assert "A different amount, scope, date or term is named" in files
    assert "Your reply cannot carry attachments" in files


def test_v16_is_the_production_dossier_prompt() -> None:
    assert PROPOSER_V16.prompt.key == "proposer/v16"
    assert "v16" in DOSSIER_PROMPTS
    assert "v16" in ROLE_AWARE_PROMPTS
    assert proposer_spec(_ctx()) is PROPOSER_V18
