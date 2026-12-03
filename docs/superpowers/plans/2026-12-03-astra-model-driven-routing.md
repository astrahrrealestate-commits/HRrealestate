# Astra model-driven routing Implementation Plan

> **For agentic workers:** executed inline (superpowers:executing-plans). Steps use checkbox syntax.

**Goal:** the planner's structured choices decide what Astra does, where it looks and what it shows; code only verifies.

**Architecture:** `ConciergePlan` gains flat choice fields with safe defaults (stored plans stay valid). The executor
and the research loop read those fields instead of matching the owner's words. The `/ask` route assembles its answer
from step results in small modules.

**Spec:** [design](../specs/2026-12-03-astra-model-driven-routing-design.md)

## Global Constraints
- No keyword or pattern over the owner's words decides an action, a source or a card. Output guards stay (redaction,
  injection screen, reply screen, SQL validation, send gates).
- Recipients never come from model output: owner-typed addresses and the owner's named contacts are still read from his
  own text (ADR 0022).
- Published prompts are immutable: new `concierge/v14`. Contracts live once in `app/contracts`.
- TDD; `make check` green before done. No commit or push without the owner asking.

## Review Focus
- Old stored plans without the new fields must still validate and run.
- A chosen source with nothing in it must not end the answer: the other tools open after one chosen lookup.
- A model-invented case id in `show_cases` must show no card and reveal nothing.
- Planner failure must produce a plain statement and perform nothing, including for "done #ref".
- A question containing "first", "bill" or "pdf" must produce no cards unless the plan asks.

### Task 1: Plan choices in the contract
**Files:** `app/contracts/concierge.py`; test `tests/unit/contracts/test_concierge_choices.py`.
**Produces:** `LookIn(StrEnum)`: mail, documents, records, cases, calendar, web. `ConciergePlan` fields, all defaulted
and listed as required in the schema: `look_in: list[LookIn]=[]`, `deep: bool=False`, `show_cases: list[UUID]=[]`
(max 3), `not_matched: list[str]=[]` (max 3, 80 chars), `channel: Literal["gmail","whatsapp"]|None=None`,
`draft_change: bool=False`, `to_contractor: bool=False`, `reply_all: bool=False`, `new_mail: bool=False`,
`uses_chat: bool=False`. `PlanStep` fields: `calendar_action: Literal["show","book"]|None=None`,
`person: str|None=None`, `place: str|None=None`.
- [ ] Tests: old stored dict validates; four show_cases rejected; schema lists every property as required.

### Task 2: Research looks where the plan says
**Files:** `app/superagent/research_base.py`, `research.py`, `turn.py`, `app/pipeline/concierge_base.py`,
`concierge.py`, `concierge_reads.py`; test `tests/unit/superagent/test_research_scope.py`.
**Produces:** `ResearchScope(look_in: tuple[LookIn,...]=(), deep: bool=True)` in `concierge_base`; `Researcher` takes
it as a fifth argument; `SuperAgentDeps.scope`; `LOOKUP_CALLS = 2`, `LOOKUP_DEADLINE_SEC = 25.0`.
- [ ] Tests: with `look_in=[mail]` only mail tools (and opening tools) are offered on the first request; after one
  mail lookup all tools are offered; empty `look_in` offers all; `deep=False` allows 2 lookups and 25 s.

### Task 3: Drafting reads the plan, not the words
**Files:** `concierge_base.py` (`Ctx.plan`), `concierge.py`, `concierge_proposals.py`; tests in
`tests/unit/pipeline/test_concierge_draft_choices.py`.
- [ ] Remove `_STEERING_RE`, `_CONTRACTOR_WORDS`, `_REPLY_ALL_RE`, `_NEW_MAIL_RE`, `_CHAT_REF_RE`; use
  `draft_change`, `to_contractor`, `reply_all`, `new_mail`, `uses_chat`.

### Task 4: Verification says what failed
**Files:** new `app/api/agent/verify.py`; test `tests/unit/api/test_agent_verify.py`.
**Produces:** `verified_cases(plan_ids, briefs) -> list[CaseBrief]` (unknown ids dropped);
`unmatched_note(names, units, lang) -> str` (a name that does match a unit or person is not reported; close matches
offered with `rapidfuzz`); `PLAN_UNREADABLE`, `MODEL_DOWN` texts in Dutch and English.

### Task 5: The calendar step is structured
**Files:** new `app/api/agent/calendar_step.py` (moved out of `routes.py`); `calendar_match.py` takes the plan's
`place`/`person`; test `tests/unit/api/test_calendar_step.py`.
- [ ] `calendar_action="show"` lists; `"book"` proposes; unknown person or place asks, offering close matches; no
  action chosen: asks whether to look up or book.

### Task 6: The answer is assembled from results
**Files:** new `app/api/agent/result_cards.py`, `app/api/agent/titles.py`; `routes.py` loses the document shortcut,
prioritisation and multi-draft corrections, keyword cards, contractor override, street scope, canned draft overwrite,
phrase-list fallback, keyword view labels, suggestion keywords, query-card keywords, greeting and task shortcuts.
Delete `property_scope.py`, `rent_guard.py`, `fallback.py`, `draft_requests.py`, `instant.py` (texts move to
`verify.py`).
- [ ] Tests: `tests/unit/api/test_no_word_routing.py` (a question with "first", "bill", "pdf", a street name and
  "sorry" in the reply yields exactly the plan's answer, no cards); a guard test that `app/api/agent` holds no
  pattern over `req.query`.
- [ ] Rewrite the old tests that pinned the removed checks to plan-driven behaviour; delete those of deleted modules.

### Task 7: Prompt `concierge/v14`, fakes, golden cases
**Files:** `app/llm/prompts/v14/concierge.md`, `app/llm/agents/concierge.py`, `app/llm/fakes_concierge.py`,
`evals/concierge_eval.py`, `evals/golden/concierge.yaml`.
- [ ] Golden cases per removed check, each in two wordings and in Dutch; labels `expected_look_in`, `expect_deep`,
  `expect_flags`.

### Task 8: Docs and gates
ADR 0026, PROGRESS, hld, `make check`, reviewer and security review.

### Task 9 (needs the owner's go-ahead for model credit): measure and pick the planner model
`make eval agent=concierge version=v14`, latency and tokens per `prompt_name`, then prompt size and `CONCIERGE_MODEL`.
