# 0019. LLM spend: explicit reasoning levels, smaller inputs, fuller drafts

Date: 2026-11-29 · Status: accepted (user: stage token use is unsustainable). Amends ADR 0017 decision 6 and the
model list of spec 2026-11-25-m13-ai-staff.

## Context
- Gemini bills thinking as output (`gemini-3.8-flash`: $0.75 per million input tokens, $3.75 output, genai-prices).
- Most agents sent no thinking level, so the model used its default, which is `medium` for `gemini-3.8-flash` (Google's
  "What's new in Gemini 3.8 Flash"). Drafts, person memory and draft research were set to `high`.
- A draft sent up to 60,000 characters of dossier on top of the prompt, again on a retry. Astra's research resends
  every earlier tool result on each turn.
- Budgets read `model_calls.cost_usd`, which counted only a run's last request and nothing for chat or research.
- Harjot's drafts were often one or two lines (the user, 2026-11-29): `proposer/v14` had a "1-line rule" and the
  default persona asks for 1 to 3 lines.

## Decision
1. No call leaves the level to the provider, and nothing runs at `high`. `LLM_QUALITY_THINKING` (default `medium`): the
   drafts and what Harjot reads from Astra (planner, owner answers, document answers, chat, research loop).
   `LLM_FAST_THINKING` (default `low`): background work. Agents with their own `minimal` or off keep it (user's choice,
   "split", 2026-11-29).
2. The quality tier (model and caps) is the proposer and Astra's research loop; person memory and draft research are
   fast tier.
3. The dossier budget is about 26,000 characters (was 60,000). The mail being answered is never cut, the short fixed
   parts are always kept, and thread and attachments keep at least 8,000 even when that goes over the budget. The
   thread's first pass takes at most half of that room when the answered mail has attachments; short files take what
   they need and long ones split the rest. Person memory keeps the 180 s timeout; each research request now gets up to
   90 s (was the short timeout).
4. Astra: 8 lookups (was 10), and shorter mail (6,000), attachment (4,000) and thread (10,000) reads.
5. `model_calls` records the cost of every request of a successful run, also for chat and research.
6. `proposer/v15` replaces the 1-line rule with "Length and clarity": 4 to 8 sentences, 2 to 4 for a clean approval
   or closing reply, never filler or facts the data lacks.

## Consequences
- The saving is not measured yet: compare `model_calls` per `prompt_name` before and after the stage deploy.
- Astra's research thinks more than before (`low` to `medium`); the trims and the 8-lookup cap offset part of it.
- Longer drafts cost more output tokens than one-liners did.
- Long attachments are clipped sooner (12,000 characters each for the current mail, head and tail kept).
- A daily spend cap (`LLM_DAILY_BUDGET_USD`) is now meaningful but stays unset: the amount is the owner's choice.
  A failed run still records no cost.
- Recorded cost rises on paper after the deploy (more requests counted): the `llm_cost_usd` drift alert may fire once,
  and a configured budget trips sooner.
- `gemini-3.8-flash` has no `minimal` level: `minimal` and off are sent as `low`.
- For dossier drafts every length limit in the owner's persona is replaced by "Length and clarity", not only the
  one-line rule; `<owner_guidance>` still sets length.
- Not evaluated at the new levels: the concierge planner (unchanged in effect, `medium` was the default), Astra's
  research (`low` to `medium`, watch its latency), person memory, query agent, retrieval and document readers (default
  `medium` to `low`).
- Open: on prod the fallback `gemini-2.5-flash-lite` turns `medium` into a thinking budget of 8,192, above the 4,000
  output cap of the planner and the 1,500 of the chat; replace that fallback with a 3.x model before relying on it.
- Open: the draft card can list a source the budget dropped before the model saw it.

## Eval of `proposer/v15` (real `gemini-3.8-flash`, 19 dossier cases, 2026-11-29)
Final prompt text, three runs against two fresh runs of `v14`:

| metric | v14 | v15 |
|---|---|---|
| hard pass | 0.95, 0.95 (mean 0.95) | 1.00, 0.95, 0.95 (mean 0.97) |
| judge pass | 0.89, 0.95 (mean 0.92) | 1.00, 0.95, 0.89 (mean 0.95) |
| generic rate / escalation | 0.00 / 1.00 | 0.00 / 1.00 |
| median words | 64, 69 | 102, 98, 96 |

Runs vary by several cases, so read this as "holds `v14`, about 45% longer", not as better. The hard checks include the
new minimum lengths, which favour `v15`. Earlier `v15` wordings failed more: padded replies invented a boiler pressure,
deposit rules and a start day for a notice period; the last prompt rules target those. Still seen in `v15` and `v14`
alike: the legal-letter case states the date of an earlier report (it is in the thread, which the judge cannot see) or
assumes a planned inspection took place. Rollback: return `PROPOSER_V14` in `proposer_spec`.

## `proposer/v16` pinned (2026-11-30)
v16 closes routine matters at once, asks for the one thing missing, does not close large or risky ones, and names what
the files show. Real `gemini-3.8-flash`, 22 dossier cases (three new; the large quote and the differing invoice now
fail when closed or left without a note for Harjot), one run each of the final prompt:

| metric | v15 | v16 |
|---|---|---|
| hard pass | 0.86 | 0.95 |
| judge pass | 0.86 | 0.91 |
| generic rate / escalation | 0.00 / 1.00 | 0.00 / 1.00 |
| median words | 96.5 | 96 |

One run per version and runs vary by a few cases, so read it as "no worse", not as proof. v16's misses: a lease
question that ends without a next step, a works request that does not mention the residents, and a legal letter citing
10 November (the thread line's date, which the judge does not see). Rollback: return `PROPOSER_V15` in `proposer_spec`.
