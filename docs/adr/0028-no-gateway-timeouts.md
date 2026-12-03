# 0028. Astra: every layer outside a turn waits longer than the turn can run

Date: 2026-12-03 · Status: accepted (owner: "no 504s, ever"). Amends ADR 0025 decisions 1 and 4.

## Context
ADR 0025 sized a turn at 90 s streamed and 55 s direct so that it stayed under a 60 s load balancer. Running Astra on the
real model (2026-12-03) showed a draft alone takes 47 to 90 s (the proposer at `LLM_QUALITY_THINKING=medium`; 13 to 22 s
at `low`), outside the budget. Two drafts, or a search and a draft, pass 55 s without anything being wrong. In AWS the
load balancer's idle timeout was still the 60 s default (Terraform said 150 s, applied by nobody), uvicorn closed idle
connections after 5 s, the Vercel proxy route had no `maxDuration`, and the browser gave up reading a dropped stream
after 90 s.

## Decision
Every layer is larger than the one inside it, and a test (`tests/unit/test_gateway_timeouts.py`) reads them all:

| Layer | Value |
|---|---|
| research run (`SUPER_AGENT_DEADLINE_SEC`, code default and Terraform) | 120 s |
| `/ask` turn budget | 240 s |
| `/ask/stream` turn budget (a status frame every 2 s) | 270 s |
| Vercel proxy `maxDuration` for the stream route | 300 s |
| browser request limit / stream recovery window | 330 s / 300 s |
| ALB `idle_timeout` (module default, prod, stage) | 400 s |
| uvicorn `--timeout-keep-alive` (above the ALB's, so the balancer never reuses a connection the server closed: a 502) | 420 s |

## Consequences
- Needs `terraform apply` for prod and stage (ALB idle timeout, task definition `SUPER_AGENT_DEADLINE_SEC`); the CD only
  swaps the image, so the code default alone does not change a running task. Not applied from this session.
- A slow question now runs for minutes instead of failing at one minute. The stream shows "researching" frames
  throughout; `/ask` (non-stream) shows nothing until done.
- The budget does not bound the draft writer: a turn with several drafts can still pass 240 s. The 400 s idle timeout
  absorbs that; cutting the cost (`LLM_QUALITY_THINKING=low`) is a quality decision left to the owner.
- The 504 at the Vercel proxy (function time limit) needs the plan's `maxDuration` ceiling to be at least 300 s.
