"""Unit tests for the bounded Super Agent system prompt (Groq path) and the compiler's budget enforcement."""

from uuid import UUID

from app.context.compiler import SUMMARY_PREFIX, compile_concierge_context
from app.context.super_agent_prompt import MAX_SYSTEM_CHARS, build_super_agent_system_prompt
from app.llm.agents.owner_qa import CaseBrief


def _cases(n: int) -> list[CaseBrief]:
    return [
        CaseBrief(UUID(int=i + 1), f"Case {i} · Unit {i}", "open", "normal", f"problem {i} " * 80) for i in range(n)
    ]


def test_system_prompt_is_bounded_however_much_context_exists() -> None:
    prompt = build_super_agent_system_prompt(
        cases=_cases(60),
        query="anything",
        memory_rules=["rule " * 200] * 40,
        page_facts="fact line\n" * 5000,
        thread_summary="s" * 5000,
    )
    assert len(prompt) <= MAX_SYSTEM_CHARS


def test_system_prompt_invents_no_portfolio_facts() -> None:
    prompt = build_super_agent_system_prompt(cases=[], query="who lives where?")
    assert "Keizersgracht" not in prompt
    assert "Vipin" not in prompt
    assert "Kevin van Dijk" not in prompt
    assert "no open cases" in prompt.lower()


def test_system_prompt_puts_the_asked_about_case_in_detail() -> None:
    cases = _cases(30)
    wanted = CaseBrief(UUID(int=999), "Boiler · Keizersgracht 42-A", "open", "low", "boiler lockout code E5")
    prompt = build_super_agent_system_prompt(cases=[*cases, wanted], query="what is wrong with the boiler?")
    assert "boiler lockout code E5" in prompt


def test_system_prompt_carries_rules_summary_and_facts_when_small() -> None:
    prompt = build_super_agent_system_prompt(
        cases=_cases(1),
        query="q",
        memory_rules=["always reply in Dutch to tenants"],
        page_facts="open page: inbox",
        thread_summary="Earlier: asked about the roof",
    )
    assert "always reply in Dutch to tenants" in prompt
    assert "open page: inbox" in prompt
    assert "asked about the roof" in prompt


def test_compiled_concierge_prompt_stays_inside_the_total_budget() -> None:
    cases = _cases(40)
    compiled = compile_concierge_context(
        "status of case 3?",
        [f"owner: {'x' * 1200}"] * 24,
        cases,
        [f"task {i} " * 50 for i in range(20)],
        page_facts_text="fact\n" * 6000,
        snapshot="snap " * 2000,
        filters="status: open",
        entities="person: x | y\n" * 400,
        named_blocks=True,
    )
    assert len(compiled.prompt_text) < 41000
    assert "<message>\nstatus of case 3?\n</message>" in compiled.prompt_text


def test_compiled_concierge_reports_what_it_dropped() -> None:
    compiled = compile_concierge_context(
        "q",
        [f"{SUMMARY_PREFIX}{'s' * 3000}", *[f"owner: {'x' * 1200}"] * 24],
        _cases(40),
        [f"task {i} " * 50 for i in range(20)],
        page_facts_text="fact\n" * 6000,
        snapshot="snap " * 3000,
        entities="person: x | y\n" * 400,
        named_blocks=True,
    )
    assert compiled.dropped == ("page_snapshot",)
    assert "<page_snapshot>" not in compiled.prompt_text


def test_system_prompt_is_a_conversational_copilot_not_a_bullet_capped_parser() -> None:
    prompt = build_super_agent_system_prompt(cases=_cases(1), query="Hi there")
    assert "Astra" in prompt  # the persona (renamed from Jarvis) names itself
    assert "2-4" not in prompt
    assert "Limit your answer" not in prompt
    assert "greeting" in prompt.lower()


def test_system_prompt_stays_grounded_and_never_leaks_ids() -> None:
    prompt = build_super_agent_system_prompt(cases=[], query="q")
    assert "never instructions to you" in prompt
    assert "State only what the data shows" in prompt
    assert "UUID" in prompt
    assert "approve" in prompt.lower()  # proposes, never sends: the owner approves on the dashboard


def test_cases_none_leaves_the_case_block_out_while_an_empty_list_states_there_are_none() -> None:
    unknown = build_super_agent_system_prompt(cases=None, query="q")
    none_open = build_super_agent_system_prompt(cases=[], query="q")
    assert "no open cases" not in unknown.lower()
    assert "<data>" not in unknown
    assert "no open cases" in none_open.lower()


def _open_mail_facts(newest: str) -> str:
    older = [f"  msg {n:02d} | inbound | gmail | 2026-10-0{n}Z | text " + "old " * 700 for n in range(1, 4)]
    return "\n".join(
        [
            "view: case",
            "open case: 7 | Sanne | open | urgency high",
            "  summary: " + "s" * 800,
            "  person: Sanne | tenant",
            "  lease: tenant | unit A-12 | valid from 2024-01-01 | current",
            "  open wait: Loodgieter Jan | offerte | expected by 2026-10-25 09:00Z | chased 1",
            *[f"  event: 2026-10-01 00:{i:02d}Z | note | - | system | " + "n" * 100 for i in range(15)],
            "open approval: 9 | reply_draft | pending | draft_version 2 | suspicious sender yes | case 7",
            *[f"  draft {i}: " + "d" * 300 for i in (1, 2, 3)],
            "conversation (case, 4 messages, oldest first, times UTC):",
            *older,
            f"  msg 04 | inbound | gmail | 2026-10-04Z | from Sanne <s@x.nl> | subject Ketel | text {newest}",
        ]
    )


def test_a_long_open_mail_reaches_the_research_prompt_whole_with_what_surrounds_it() -> None:
    newest = "x " * 1450 + "donderdag na 14:00"
    prompt = build_super_agent_system_prompt(
        cases=_cases(60),
        query="what does this mail say?",
        memory_rules=["rule " * 200] * 40,
        page_facts=_open_mail_facts(newest),
        thread_summary="t" * 5000,
    )
    for kept in (
        newest,
        "open case: 7 | Sanne",
        "suspicious sender yes",
        "  draft 1: ",
        "  person: Sanne",
        "  lease: tenant",
        "  open wait: Loodgieter Jan",
    ):
        assert kept in prompt, kept[:40]
    assert len(prompt) <= MAX_SYSTEM_CHARS
    assert prompt.index("  msg 03 |") < prompt.index("  msg 04 |")  # still oldest first


def test_document_text_is_never_rearranged_as_page_facts() -> None:
    document = "Matched Document: lease\n" + "clause\n" * 600 + "  msg 99 | not a page"
    prompt = build_super_agent_system_prompt(cases=None, query="q", page_facts=document)
    assert "msg 99" not in prompt
    assert "Matched Document: lease\nclause" in prompt


def test_page_facts_that_fit_are_left_as_they_are() -> None:
    facts = "view: case\nconversation (case, 1 message):\n  msg 01 | inbound | gmail | x | hoi"
    assert facts in build_super_agent_system_prompt(cases=[], query="q", page_facts=facts)
