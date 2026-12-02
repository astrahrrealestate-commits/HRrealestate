# 0024. A stalled model call fails over in 30 s, and a fallback thinks at most `low`

Date: 2026-12-02 · Status: accepted (user, 2026-12-02). Builds on ADR 0019 (reasoning levels).

## Context
- Stage answered `ModelHTTPError 504 gemini-3.8-flash: Deadline expired` after about 59 s. A stalled call waited out the
  whole request timeout (the interactive agents' 60 s, `app.llm.tiers.INTERACTIVE_TIMEOUT_SEC`) before the provider
  answered 504, so `FallbackModel` only tried the next model after a minute.
- Stage's `LLM_FALLBACK_MODELS` was `openai:gpt-4.1-mini` with no OpenAI key, so that fallback was skipped and nothing
  caught the 504 at all.
- Pydantic AI applies run-level settings over a model's own, so a fallback cannot be pinned to a lower reasoning level
  through its constructor: the level asked for the primary (`medium` for drafts, research and Astra's answers) would
  also reach the fallback.

## Decision
1. Every real model built by `build_model` sits behind `GuardedModel` (`app/llm/guarded_model.py`), a Pydantic AI
   `WrapperModel`. No new retry or queue code: it uses `FallbackModel` and the stream API the library has.
2. **First-token deadline.** `request` streams internally. No first token within `LLM_FIRST_TOKEN_TIMEOUT_SEC`
   (default 30; 0 switches it off) is a `ModelHTTPError(504)`: `FallbackModel` fails over at once, and a plain run
   retries it as transient like any 5xx. Opening the stream counts toward the deadline. After the first token nothing
   cuts the call except its own total timeout, which is unchanged (`LLM_TIMEOUT_SEC`, `LLM_QUALITY_TIMEOUT_SEC`, the
   60 s interactive floor), so a healthy 20 to 40 s answer finishes. The caller still receives one complete
   `ModelResponse`, so no agent code changes.
3. **Fallbacks are capped.** `LLM_FALLBACK_THINKING` (default `low`) lowers the requested level for fallback models
   only and never raises it (`minimal` stays `minimal`, thinking switched off stays off). The primary keeps the level
   its tier asks for.
4. The long-document agents (`tiers.SLOW_AGENTS`: person memory, document reader, OCR, classifier, quote reader) get no
   first-token deadline: a scanned or long document legitimately takes longer than 30 s before its first token.
5. Stage and prod set `LLM_FALLBACK_MODELS=google-gla:gemini-3.5-flash,google-gla:gemini-3.5-flash-lite` (Gemini only: prod
   refuses any other provider at start-up), `LLM_FALLBACK_THINKING=low`, `LLM_FIRST_TOKEN_TIMEOUT_SEC=30`. A test reads
   the terraform files and runs the values through `Settings` and the prod start-up check.

## Consequences
- A stall costs at most 30 s before the fallback starts, not 59 s.
- **Risk: false failovers.** Gemini does not stream its thinking, so with `medium` thinking the first token arrives
  only when thinking ends. A healthy draft that thinks for more than 30 s would be cut and answered by the `low`
  fallback, at lower quality. If model call logs show 504 "No first token" on calls that would have succeeded, raise
  `LLM_FIRST_TOKEN_TIMEOUT_SEC` or set it to 0 (an env change, no deploy of code).
- A fallback answer is written at `low` thinking, so it is faster and cheaper, and can be thinner than the primary's.
- The fallback names could not be checked against the key (ECS Exec to run `app.dev.gemini_models` answered
  `TargetNotConnected`). Evidence instead: `gemini-3.5-flash-lite` is prod's fallback today and its logs show no 404;
  `gemini-3.5-flash` is a known Gemini name; `gemini-2.5-flash-lite` answers 404 for this key (38 times on the prod
  worker, Nov 27 to Dec 1), so old names are not safe. A first draft named `gemini-4-hydrogen`, which appears nowhere
  (not in Pydantic AI's known names, not in 14 days of logs); the user chose to drop it. A name the key cannot call
  answers 404 and `FallbackModel` moves on, so the cost is one failed hop, not an outage.
- With no fallback configured, a stall now raises the 504 at 30 s instead of the timeout at 60 s; the step retry is
  unchanged.
