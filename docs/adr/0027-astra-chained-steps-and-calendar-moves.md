# 0027. Astra: steps that build on each other, names checked, calendar moves

Date: 2026-12-03 · Status: accepted (owner: stage QA, "make parallel work parallel and sequential work sequential").
Builds on ADR 0026.

## Context
"Find the mails from X and draft a reply" listed the mails and stopped: every plan step ran alone and nothing was
handed on, while a draft step needs a case id the planner cannot know before the lookup. A question naming one property
could be drafted on a neighbour's case, `show_drafts` needed a case id, and the calendar step could only list or book.

## Decision
1. **Order** (`pipeline/concierge_chain`): slow reads next to each other (inbox search, documents, data query) run in
   parallel, each on its own session. Everything else runs alone in plan order. A step with `uses_step` runs after the
   step it names. A transient error still stops the turn so it is retried.
2. **Handover**: only case ids read again from the company's own rows pass on (`concierge_handover`). Exactly one, or
   the newest with `pick: latest`; none or several is said and nothing is done. The earlier step's summary reaches only
   the writer of a new mail, sanitised, as data, and the chat answer says the draft used it. No task, recipient or
   instruction comes from it.
3. **Names are checked** (`concierge_named`): a case step carrying `place` or `person` runs only on a case about it;
   otherwise Astra says so and offers the open cases that are.
4. **Recipient with two names**: the plan's `person` picks the recipient, but only a classified contact whose full name
   the owner wrote in this message. Addresses still come from the directory (ADR 0022).
5. **`show_drafts` without a case** looks among the waiting drafts by person, property, case ref or newest; read-only.
6. **Calendar time is structured**: the planner supplies `on` (YYYY-MM-DD), `at` and `until` (HH:MM); code only
   validates them (a real day, a real clock time, not in the past). Missing or invalid means Astra asks for that half
   only; a booking is never built from a time read out of the owner's words. A role ("the plumber") is the plan's
   `trade`, matched against the recorded trade of contractors: one is used, several are asked about, none is said.
7. **Reused text is said on the approval card**: a draft that took chat text, an earlier turn or a lookup stores fixed
   notes on its action; the chat answer and the Inbox card both show them.
8. **Calendar**: `search` (by day, property, person; overlaps named) and `reschedule`. A move is only proposed; the
   owner's button posts `POST /api/calendar/events/{id}/move`, the same update as the existing PATCH. A missing day or
   time is asked for on its own.

## Consequences
- Planner prompt `concierge/v15`. Nothing here is proven against a real model; the new golden cases are `real_only`.
- A parallel lookup may finish although a sibling failed; both are reads and the retried turn repeats them.
- The move button carries the new times in its address; they are applied only on the owner's signed-in click.
- The pattern reader in `llm/agents/calendar.py` stays only for the calendar API's own `propose` route, where the
  owner types the request into a form.
- Not covered: handing a quote's or invoice's text into a reply on an existing thread (only a new mail gets it).
- A lookup's text reaches the mail writer only as a `<lookup>` block of its own (`enhance_style/v2`: untrusted data), and
  the "used the lookup" note is stored only when the model call actually got it (the template fallback does not).
- The move button carries `expectStart`; a changed event gives 409, and times that are naive, inverted or past give 422.
- Known and accepted: the plan's `trade` is not checked against the owner's words (that would be word matching); the
  card shows who is invited and the owner's click is the control. `pick: latest` is the newest only for message and
  document lookups; for list results it is the first row. A retried turn can make a second new-mail draft (compose has
  no turn key; it did not before either). A move does not notify invitees (no `sendUpdates`).
- Found by running Astra on the real model (2026-12-03): a task that follows a lookup now needs exactly one case from
  it (none or several is said, nothing is created); a mail after a lookup takes its subject from the search step's text
  (search and document lookups only, plain text, cut at a word) while its content stays the owner's words and the
  lookup block; a new mail's answer names its recipient (shown as sent to) and subject; a booking with nobody invited
  is just "an appointment"; planner prompt v17 sends a weekday that is today but already past to next week.
- Real-model cost found: the draft writer takes 47-90 s per draft at `LLM_QUALITY_THINKING=medium` and 13-22 s at
  `low` (not decided; draft quality at `low` was not judged). It is outside the turn budget.
