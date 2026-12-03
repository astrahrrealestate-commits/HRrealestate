# 0026. Astra: the planner's choices decide, code verifies

Date: 2026-12-03 · Status: accepted (user: no keyword or pattern logic; it fails with a client's own wording and looks
like an answer). Design: [spec](../superpowers/specs/2026-12-03-astra-model-driven-routing-design.md). Supersedes the
keyword guards added around the planner since 2026-11.

## Context
The planner decided intent, then `api/agent/routes.py` second-guessed it with words from the owner's message: a
document shortcut, prioritisation and multi-draft corrections, case and quote cards, a contractor override, a street
pattern that replaced the answer, canned text over answers containing "which" or "sorry", keyword view labels, table
titles, follow-up pills, thread titles and fallback answers; drafting and calendar booking matched words too.

## Decision
1. `ConciergePlan` carries the choices as flat fields with empty defaults (`concierge/v14`): `look_in`, `deep`,
   `show_cases`, `not_matched`, `channel`, `draft_change`, `to_contractor`, `reply_all`, `content_earlier`, `new_mail`,
   `uses_chat`; a
   calendar step carries `calendar_action`, `person`, `place`.
2. The research loop starts with the search tools of `look_in`; the others appear once a lookup was made. `deep` false
   means 2 lookups in 25 s.
3. Code verifies: case ids against those the planner was shown, names against the company's rows (close matches are
   offered, nothing is substituted), column names label data tables, recipients still come only from the database or
   the owner's typed addresses (ADR 0022).
4. A failure is said plainly (unreadable plan, model down, budget spent) and nothing is performed. There is no keyword
   fallback, no greeting table and no direct task command on the Super Agent route.

## What code still matches in the owner's words
Recipient resolution only: typed email addresses, `cc`/`bcc` clauses and saved contact names (ADR 0022), and the day
and time of a booking, read from the calendar step's sentence by `llm/agents/calendar.py` (no time stated: he is asked).
Output guards (redaction, injection screen, reply screen, unsupported pills, SQL validation) are unchanged. The owner
channel (WhatsApp commands, outage commands in the workflow path) is outside this decision.

## Consequences
- Typing "pause" on the dashboard now needs the planner. So that sending can be stopped when the model is down or its
  budget spent, Settings, Channels has Pause and Resume buttons on the existing `/api/v1/company/pause|resume` routes
  (administrators).
- Behaviour now rests on the planner following `concierge/v14`. Offline tests prove what code does with a plan, not
  what a real model plans: the golden set has 18 new `real_only` cases and has not been run against a real model.
- Quote cards under money questions are gone; quotes show through query tables, documents and research.
- Every question, including "hi", costs a planner call.
- Rollback of the prompt alone is not possible: `v13` never fills the choices. Revert the commit.
