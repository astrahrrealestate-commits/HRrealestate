# Astra: step chaining, parallel reads and the uncovered QA items

Date: 2026-12-03 · Status: implemented, see [ADR 0027](../../adr/0027-astra-chained-steps-and-calendar-moves.md) for what was built
(parallel only for slow reads; no storage change was needed for reschedule).

## Scope
1. Multi-step plans: dependent steps get the earlier result; independent reads run in parallel (Q191, Q194, Q195,
   Q196, Q200, N008). Removes "look something up and then draft it" from the routing design's non-goals.
2. A named property or person that does not match the chosen case: ask, never draft (Q103, Q106, Q248).
3. `show_drafts` finds a pending draft by person, case reference or "the draft just composed" (Q101, Q105, Q108).
4. Calendar: search, conflicts, reschedule, ask only for the missing field (Q166, Q168, Q169, N004).
5. Compose answers name recipient and subject. `open_view` is never empty (check after the routing work).

## Rules kept
No word matching over the owner's text to decide anything. Planner choices decide; code verifies against rows.
Recipients from the database. Nothing sent or moved without the owner's click.

## 1. Chaining
- `PlanStep.uses_step: int | None`: index of an earlier step in the same plan. A forward or self reference is
  rejected for that step only.
- Executor groups steps into waves. A wave holds steps whose producer has finished. Read intents in one wave run in
  a thread pool (own session each, context copied for step callbacks, shared turn budget). Write and draft intents
  run one at a time in plan order. Results are returned in plan order; step index (redraft key) is unchanged.
- Handover: the producer returns verified case ids from its rows. Exactly one: the consumer without a `case_id`
  takes it, and it joins `known_cases` for that step only. None or several: the consumer asks, listing the matches. A `create_task` after a lookup needs exactly one case too.
  A consumer whose own `case_id` is not among the producer's cases is not run.
- Text handover (summary for `create_task`, `compose_mail`, drafting): untrusted data, sanitised, inside the data
  delimiters; never a recipient, id or instruction.
- Producer failed: its dependants are skipped with the reason; other steps still run.
- Needed in producers: `search_inbox`, `find_document` and calendar search return case ids on their rows.
- Replay: a retried turn gives the same waves and the same redraft keys.

## 2. Named entity check
The planner's `place`/`person` (as the owner named them) are resolved against company rows. Chosen case outside the
resolved unit or person: that step does not run; Astra asks and offers the real matches.

## 3. show_drafts
Case id optional: resolve pending approvals of this company by case, by the person named in the step, or the newest
draft created in this conversation. One: show it. Several: list and ask.

## 4. Calendar
Structured actions on the plan: show, book, search, conflicts, reschedule. Reschedule and book only propose; the
owner's button calls the existing endpoint. Missing date, time or event: ask for that one thing and keep what was
given. Attendee is optional.

## Not reproduced
Q166 ("Something went wrong") and Q248 need stage logs or a re-run. Nothing here ran against a real model.

## Tests (failing first)
Wave order; parallel reads proven overlapping; write order; zero/one/many handover; foreign case id; injection text
in a producer summary; producer failure; replay keys; each QA question as a plan-level case.
