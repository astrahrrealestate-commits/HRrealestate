# 0025. Astra: one time budget per turn, fewer model calls, recoverable streams

Date: 2026-12-03 · Status: accepted (user: Astra is slow, wastes tokens and says the server is unreachable).
Amends ADR 0019 decision 1 (Astra's reasoning level) and decision 4 (research lookups).

## Context
Stage QA of 233 questions (2026-12): 19 `HTTP 504` at 60.2 s, 12 s median and 15 s average for the rest, three empty
answers to "open inbox / approvals / calendar". In the code:

- Every non-greeting question calls the planner.
- Timeouts added up: planner (60 s, 30 s first-token failover over three models), research (270 s), and, when the
  research returned nothing, a **second** research loop (270 s) and then the chat answer.
- One research lookup hid more model calls: a database question tried a raw Gemini HTTP call with no thinking level and
  a 12 s timeout, then the recorded agent call, then a prose call whose output the loop discarded; a document search
  made a query-rewrite call and a rerank call.
- The research loop thought `medium` on every tool turn, and its rules pushed it to search several places.
- 504 at 60.2 s is the load balancer's default idle timeout. Terraform says 150 s, but the CD only swaps the image, so
  that value (and the 2026-12-02 LLM variables) reaches AWS only when someone applies it.
- A stream that dropped after the question was accepted showed "Unable to reach the EstateOS backend", although the
  server finished the turn and stored it.

## Decision
No keyword or pattern matching decides what a question needs: the client words things as they like, and a pattern
that guesses wrong looks like an answer. An exact-command shortcut was built and removed the same day.

1. **One turn, one budget** (`api/agent/turn_budget`): 90 s on `/ask/stream`, 55 s on `/ask` (silent until done, so it
   must stay under 60 s whatever the proxy). Research and the chat fallback get only what is left; a turn runs the
   research loop at most once. `SUPER_AGENT_DEADLINE_SEC` default and Terraform: 270 to 75.
2. **No unread model calls.** SQL is proposed by the one recorded agent call (the published prompt is identical to the
   removed raw call's); the research loop asks the query agent for rows only; its document search skips the query
   rewrite (the loop writes the keywords). Reranking stays: it is what keeps unrelated mail away from the loop.
3. **Think lightly while he waits.** New `LLM_ASTRA_THINKING` (default `low`) for the research loop, the chat answer,
   owner and document answers. Drafts keep `LLM_QUALITY_THINKING` (`medium`).
4. **Look in one place first.** The research rules start from the open page and conversation, then the one source the
   question is about, and widen only when that does not answer.
5. **A dropped stream is recovered, never re-asked.** The stream's first frames name the conversation and turn; the
   dashboard reads the stored answer back for up to 90 s. A question is never sent twice (it could draft twice).

## Consequences
- Heavy research that used to run for minutes now ends inside the budget: it answers from what it found, or says it
  ran out of time and what it checked.
- Without the rewrite call a research document search no longer gets a stored fact beside its passages, nor the
  planner's hypothetical passage; the glossary, both-language rules and `open_document` have to cover it.
- Not measured against a real model: latency, token use and answer quality at `low`, with the new research rules, and
  without the rewrite call. Re-run the Stage QA pack after deploy; compare `model_calls` per `prompt_name`. Rollback
  for thinking: `LLM_ASTRA_THINKING=medium`.
- A plain model call's timeout is per attempt, so a three-model fallback chain can use up to three times what was
  left; drafting runs under its own timeouts.
- The planner call itself is not bounded by the turn budget (its own timeout and failover apply), so a provider that
  stalls on all three models can still exceed it; the rest of the turn then starts nothing new.
- Outside this change, and able to make the API unreachable: the stage nightly stop (21:00 to 06:00 UTC), the weekly
  RDS password rotation that the app's secret does not follow, deploys of a single API task, and the memory of a 1 GB
  task that loads the translation models in the API because AWS runs `ENV=dev`.
