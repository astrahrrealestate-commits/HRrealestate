# EstateOS progress

Tick an item only with `/check` evidence. Milestone definitions: [build-plan.md](build-plan.md).

## M0 Prerequisites (owner: user + Harjot)
- [ ] Google Cloud project inside Harjot's Workspace, OAuth app Internal
- [ ] WhatsApp test number
- [ ] Coexistence route confirmed (Meta direct or partner) — open, see tech-stack.md "Open decisions"
- [ ] Hosting provider (EU) chosen — open
- [ ] LLM provider confirmed (OpenAI EU default) — open
- [ ] OpenAI org with EU data processing agreement
- [ ] BRIXX Data API access (replaces the export, ADR 0010): token in `.env`, IP whitelist for the dev machine and a fixed production egress IP (see the BRIXX data mirror section)
- [ ] Labeller named for first 100 emails

## M1 Skeleton + contracts + first migration
Spec: [2026-10-05-estateos-m1-foundation-design.md](superpowers/specs/2026-10-05-estateos-m1-foundation-design.md)
- [x] Claude harness v1 (CLAUDE.md, hooks, agents, skills, Makefile)
- [x] HLD, tech stack, ADR 0001–0004, dev pipeline, harness v2 (/ship, pre-commit, practice guards)
- [x] Implementation plan written — `docs/superpowers/plans/2026-10-05-m1-foundation.md`
- [x] pyproject + uv lock + tooling config; pre-commit installed — G1: "Contracts: 3 kept, 0 broken", "1 passed"; pre-commit 17/17 passed
- [x] core: settings, logging, ids, errors, telemetry — G1 "10 passed", contracts 3 kept
- [x] six contracts + unit/property tests — G1 "104 passed", LLM strict-schema test; reviewer VERDICT: ship
- [x] test infra: testcontainers Postgres, DBOS fixture, recorded() loader — factories deferred to M2 (deviation recorded in spec §1)
- [x] SQLAlchemy models (24 tables) + first Alembic migration + roundtrip/drift/CHECK-value tests — G2 "114 passed" + "13 passed"; reviewer VERDICT: ship
- [x] FastAPI app + health endpoints — G2 "124 passed" + "21 passed"; reviewer VERDICT: ship
- [x] DBOS app + worker (`--selfcheck`) + `timer_sweep` cron — G2 "116 passed" + "20 passed", cov 95.67%; reviewer VERDICT: ship
- [x] Dockerfile + compose (postgres, migrate, api, worker) — `make smoke`: "api ready: ok", "worker: ok", "logs: clean"
- [ ] **decision for user:** add dev dep `httpx2` (starlette TestClient successor; blocked by permission classifier in Task 7) — then drop the filterwarnings ignore
- [x] import-linter contracts green — "Contracts: 3 kept, 0 broken" (app.main + app.worker required)
- [ ] GitHub Actions CI — workflow committed; **first green run pending: no git remote yet (user to add + push)**
- [x] G5 `make smoke` green + whole-branch reviewer `ship`; `make cov` 145 passed / 96.06%; `make audit` no known vulnerabilities

## M2 Ingestion (branch m2-channels; plan docs/superpowers/plans/2026-10-06-m2-channels.md)
- [x] T1 settings + prod safety; T2 storage port; T3 WhatsApp inbound; T4 WhatsApp outbound + media; T5 Gmail normalisation; T6 Gmail mailbox + push + drafts; T7 migration 0002 + ingestion repository; T8 webhook routes — reviewer fixes applied
- [x] (carried from M1) polyfactory factories in `tests/factories.py`
- [x] (carried from M1 review) company_id required on every ingestion read/write; cross-tenant integration tests (T7)
- [x] (from T6 review) push route: resolve channel account by notice.email; unknown mailbox → 2xx, log, enqueue nothing (T8)
- [x] (from T8 review, Task 9) gmail_sync serialised (dedicated `gmail_sync` queue, concurrency 1; cursor compare-and-swap, no lock across Gmail calls); notice.history_id ≤ stored → no-op
- [x] T9 ingestion workflows (process_event, gmail_sync/backfill/watch_renew, hourly requeue of retryable failures + stranded `pending`) — reviewer fixes applied
- [x] T10 simulator (`python -m app.dev.simulate seed|wa|wa-button|gmail|demo`) + parity suite + `make sim-demo` — G5 "sim.demo.ok gmail=2 owner_buttons=1 whatsapp=2"; reviewer VERDICT: ship (mediums fixed)
- [x] T11 live harness: `make live-check [k=…]` (tests/live, `@pytest.mark.live(*settings)`, deselected by default, exits 2 listing missing names before any provider call), docs/go-live-channels.md; 360dialog webhook signature (`x-360dialog-signature`) supported — G2 green, no live run (no credentials)
- [ ] (T11 deviation, recorded) live checks are standalone smoke tests per real adapter, not `live` params of the tests/contract suites; real-adapter edge cases (NotFound, HistoryExpired) stay covered by recorded-HTTP contract tests only
- [ ] **decision for user:** 360dialog without a partner platform secret sends unsigned webhooks (rejected by design) — Meta Cloud API, get the platform secret, or approve custom-header auth
- [x] **decided (2026-10-08):** Gmail OAuth consent via `make gmail-consent` (dev dep `google-auth-oauthlib`, two minimal-scope token files, mailbox + exact-scope checks, never inside the repo) — G1 "703 passed"; reviewer VERDICT: ship (lows fixed)
- [x] whole-branch review fixes: prod boot refuses empty settings / missing bucket / missing creds file; postgres-safe WhatsApp payloads + filenames; single-company unparsed records; media failure keeps the message; resync race; spam→inbox relabel ingested; hour-bucketed requeue ids + `ingest.requeue_exhausted` + runbook; Meta `subscribed_apps` + echo field in go-live doc; modules split under 300 lines
- [x] (from M2 branch review, low) cache one verified Gmail mailbox client per address per thread (`app/channels/registry.py`)
- [ ] (from M2 branch review, low) migration: gmail `channel_accounts.address` lower-case CHECK or unique `(channel, lower(address))` (lookups are case-insensitive, constraint is not)
- [ ] (from T9 review, before a 2nd company) `gmail_sync` queue: `partition_concurrency=1` + partition key = account id, so one slow mailbox never delays other tenants
- [x] (carried from M1 review) raw_event insert + DBOS enqueue in one transaction (T7, commit/rollback test)
- [x] **M2 closed** (2026-10-07): `make cov` 94.52% (601 passed), `make audit` "No known vulnerabilities found", `make harness-test` OK, `make smoke` "api ready: ok / worker: ok / logs: clean", `make sim-demo` "sim.demo.ok gmail=2 owner_buttons=1 whatsapp=2"; whole-branch reviewer VERDICT: ship (re-review after fixes). Live checks not yet run (no credentials). Merge: user decision.
## M3 Directory — deferred (user, 2026-10-07); identity-first directory instead (`app/directory/identity.py`)

Phase 1 agents spec: [2026-10-07-estateos-phase1-agents-design.md](superpowers/specs/2026-10-07-estateos-phase1-agents-design.md) · branch `m4-agents`

## M4 Understanding + call log
- [x] `llm_model` setting (default `fake`, prod refuses fake/test, openai needs key); deps pydantic-ai 2.54, pydantic-evals, genai-prices, OTLP exporter, rapidfuzz
- [x] llm core: prompt loader + sha256, data blocks (case/space-insensitive escaping), `run_agent` (model_calls row on success and failure, transient errors retried, timeout, cost, resolved model name), fake FunctionModels, Langfuse OTel
- [x] understanding agent (#2) + prompt v1; `pipeline.entry` orchestrator (#1); messages.pipeline_status + hourly requeue (max 3)
- [x] golden set + `make eval` (evals/golden/understanding.yaml, evals/run.py, make eval agent=understanding version=v1)
- [ ] agent guardrails: owner Q&A scope (`owner_qa/v2`), per-company LLM budget/call caps (disabled by default), injection scanner feeding `suspicious`, draft output guard, owner_qa scope golden set; spec [2026-10-12-agent-guardrails-design.md](superpowers/specs/2026-10-12-agent-guardrails-design.md). Integration tests for these tasks NOT run (Docker unavailable); `make check`/`make smoke` pending. G1 790 passed; G2/smoke pending (Docker unavailable)

## M5 Case engine + tasks + waits
- [x] migration 0003: tasks, waits, documents, metric_snapshots, pipeline status, Europe/Amsterdam default, chase/briefing settings
- [x] identity resolution, case repository, link stage (thread → only open case → `link_check` v2 → new), rolling `case_summary` v2, waits received reopen the case
- [x] timer dispatcher (SKIP LOCKED + lease, per-kind handlers, max 5 attempts); task + wait repositories
- [x] linking accuracy eval (evals/golden/linking.yaml, make eval agent=linking version=v2)

## M6 Proposals + rules + chasing
- [x] `Proposal` contract, proposer agent v1 (Dutch drafts, untrusted blocks), pure rules engine (100 % branch)
- [x] propose stage: actions/approvals/tasks, replay-safe, proposer-failure notice
- [x] follow-up (#5): waits after approved requests, business-day ladder (DST-safe), chaser drafts, escalation; reclaimed timers never chase twice

## M7 Owner channel + sender
- [x] sender `execute_action`: approval/version/pause/allowlist/idempotency re-checks; Gmail draft in thread; WhatsApp replies go to Harjot as copy-ready text
- [x] approval cards (list menu / buttons), owner reply (tap twice = one draft), edit → revision, unknown taps answered, local actions (reminder → task, case state)
- [x] owner commands (#6) + owner Q&A agent; WhatsApp 24 h window: owner_outbox + `estateos_pending` template, flush on Harjot's next message (migration 0004)
- [x] briefings (#7): 07:30 daily + Friday 16:00 weekly per company timezone, agent text with template fallback
- [x] G5: `make smoke` "api ready: ok", "worker: ok", "logs: clean"; `make sim-demo` "sim.demo.ok agents=ok documents=2 gmail=2 owner_buttons=1 whatsapp=2" (2026-10-08, dev DB at migration 0007, no errors in stack logs)

## M9 Document filing
- [x] classifier (metadata only) + Drive adapter + `file_document` (app/pipeline/documents.py, app/storage/drive.py, doc_classifier agent); workflow + review card

## M10 Document intelligence — spec [2026-10-21-document-intelligence-design.md](superpowers/specs/2026-10-21-document-intelligence-design.md) · plan [2026-10-21-m10-document-intelligence.md](superpowers/plans/2026-10-21-m10-document-intelligence.md) · branch `m10-document-intelligence` (worktree `../EstateOS-m10`)
Evidence: G1 `make quick` "1444 passed" · integration "523 passed" with 2 failures that also fail on the untouched `d-dashboard` base (`test_send_to_owner_dashboard_writes_feed_only`, `test_blocked_approval_tells_harjot_and_resume_runs_it`); `test_pipeline_propose::test_reply_and_escalation_await_approval_with_tasks` failed once in a full run and passed 3 of 3 alone (disk was nearly full) · migration round-trip and drift pass.
**Not run:** `make smoke`, `make sim-demo` (disk too full to build the stack), `make live-check k=drive` (no credentials; the new relocate/annotate check is written in tests/live/test_live_drive.py), a real-model `make eval agent=doc_reader version=v1`.
- [x] spec + plan (no brainstorm: user said "just start"); spec lists 3 open decisions for the user
- [x] 1 migration 0013 (was 0011 before the merge; tables: document_chunks with generated tsvector, document_links, drive_reorg_plans/items; attachment extraction and document facts columns).
- [x] 2 text extraction (pypdf, docx, plain; scans to vision; ID documents never read), ADR 0007
- [x] 3 `DocumentFacts` + `doc_reader`/`doc_ocr` agents, multimodal `run_agent`
- [x] 4 read, chunk, store in `file_document` with metadata fallback; injection-like content goes to review
- [x] 5 linking to person/unit/lease/case; ambiguous matches link nothing; owner links and removals are never overwritten
- [x] 6 search + library API (`/documents`, `/documents/{id}`, links)
- [x] 7 Super Agent `find_document`/`read_document` (concierge prompt v2), `doc_qa` with verified quotes
- [x] 8 proposer v2 cites the case's own documents only, rationale names them
- [x] 9 Drive layout v2 (`EstateOS/<unit>/<kind>/<year>`), tenant in the name, Drive description and properties; `relocate`/`annotate`
- [x] 10 owner-approved reorg plans + `drive:reorg:{plan_id}` workflow
- [x] 11 backfill workflow (`POST /documents/backfill`), `doc_reader` golden set (`make eval agent=doc_reader version=v1`; on the fake it only measures the fake)
- [x] G3 review (estateos-reviewer, 2026-10-22): verdict was fix-first. Fixed: ID text no longer kept in `model_calls` (OCR output never recorded, reader call blanked for ID documents); proposer/Q&A scope is the case, its lease and its main person, not the unit (earlier tenants' papers); `id_document` file names parse and rename correctly; backfill keeps documents unread on a budget stop and marks poison documents; model sentences with figures absent from the verified quotes are not shown; API title/summary/snippet/party names/unit hints stripped of links, emails, IBANs; unknown case never widens a search; reorg builds take an advisory lock
- [ ] known gaps from the review, not fixed: a scanned ID image is still sent to the model provider once before the reader recognises it (a cheap vision pre-check would close it); pypdf has no parse-time bound (run extraction with a timeout); link and reorg dates use UTC, filing uses the company timezone; `drive_reorg_items.document_id` has no index
- [x] **Advanced RAG (ADR 0008)**, same branch: migration 0014 (was 0012; pgvector, chunk context/page/heading/embedding, document vector, `index_version`; Postgres image becomes `pgvector/pgvector:pg16`); embedder port (fake hashing embedder + OpenAI/Gemini through Pydantic AI) and a Dutch/English term list; heading- and page-aware chunks with overlap and a deterministic contextual header; embed step (last in the filing workflow) and backfill that rebuilds stale chunks and refills vectors; hybrid retrieval (words + chunk vectors + document vectors, Reciprocal Rank Fusion); query planner (keyword variants, HyDE passage, fact label), fact-first route from stored facts, listwise reranker with a relevance floor, neighbour widening with pages; hybrid library search (`mode=hybrid` default) and cheap hybrid excerpts for reply drafts; Dutch injection scan widened (`voorgaande`, `bovenstaande`)
- [x] RAG quality gate `tests/integration/test_rag_quality.py` on a synthetic Dutch/English corpus (`evals/rag_corpus.py`, `evals/rag_eval.py`, `make rag-eval`). Offline models, quoted from the run: hybrid context_hit 1.00, doc_hit 1.00, mrr 0.92, fact_accuracy 1.00, abstain_accuracy 1.00, isolation_violations 0; the M10 full-text baseline on the same questions: context_hit 0.60, doc_hit 0.60, mrr 0.52, fact_accuracy 0.00, isolation_violations 1. **These numbers measure the mechanics only:** the offline embedder and reranker share the glossary the corpus was written with. Two `semantic` questions ("May I keep a dog?") are scored but not asserted offline and need a real embedding model
- [x] G3 review of the RAG work (2026-10-23, verdict fix-first). Fixed: passage refs hash the whole document id (UUIDv7 prefixes collided for documents created together); any embedder failure degrades to words and never raises, embeddings have a deadline and are computed before a session is held; the embed step no longer fails the filing workflow; fact answers come from leases only and match whole label words; reindex never touches ID documents and settles empty ones; changing a link marks a document for reindexing and a stale document vector is never written back; company filters added to three defence-in-depth queries; API embedder cached; pgvector pinned to 0.8.2
- [x] merged into `d-dashboard` (2026-10-23): migrations renumbered to 0013/0014 after its 0011/0012 (single head 0014); concierge prompt `v4` = their v3 plus `find_document`/`read_document`; proposer `v3` = v1 plus documents (v1 stays byte-identical when no documents are in view, their `v2` stays the owner-guided prompt); their `v2`/`v3` prompt files untouched
- [ ] real-model run of `make rag-eval` (needs EMBEDDING_MODEL, LLM_MODEL and keys), tune `KEEP_RELEVANCE`/`RRF` weights on it; recreate the dev Postgres volume (the image changed from alpine to Debian); a retrieval eval on Harjot's own documents
- [ ] sim-demo "lease question" scenario, live Drive check, real-model eval

## M12 Due diligence lite (agent) — spec [2026-10-31-due-diligence-lite-design.md](superpowers/specs/2026-10-31-due-diligence-lite-design.md) · branch `m12-due-diligence-lite`
Written without a brainstorm (user: "build the agent"); every call in the spec is marked **(my call)**. The client's own framework was not supplied: the default checklist `nl-residential-v1` is replaceable data (`dd_framework_path`).
Evidence: G1 `make quick` "2225 passed", "Contracts: 8 kept, 0 broken.", "Success: no issues found in 336 source files" · G2 `make check` "675 passed" with 1 failure, `test_maintenance_ticket_full_history` (frontend mock-data endpoint, no diligence code; not run on the base commit) · migration 0023 round trip and drift pass (`test_migration_0023.py`, `test_migrations.py`) · `LLM_MODEL=fake make eval agent=dd_reader version=v1`: kind_accuracy 1.00, claim_recall 1.00, quote_precision 1.00, clean_rate 1.00 (**measures the deterministic fake, not a real model**) · G3 `estateos-reviewer`: 13 findings, all but #13 (noise) addressed in the follow-up commit.
- [x] contracts `app/contracts/diligence.py`, `diligence_report.py`; pure engine `app/diligence/` (framework, checklist, compare, risks, verify, engine) behind an import-linter purity contract
- [x] `dd_reader` agent (prompt `v1/dd_reader.md`, fake, golden set `evals/golden/dd_reader.yaml`), quote + value verification, kind keyword check
- [x] migration 0027 (`dd_reviews`, `dd_review_documents`, `dd_document_reads`, feed kind `dd_report`), repo, service, DBOS workflow `dd:{review_id}:{run_no}` on the documents queue
- [x] API `POST/GET /diligence/reviews`, `POST /diligence/reviews/{id}/rerun`, feed card; documented in `docs/dashboard-api.md`
- [ ] real-model run of the dd_reader eval (needs LLM_MODEL and a key); tune the prompt and `KIND_KEYWORDS` on real Dutch documents (the keyword check may be too strict for unusual wording)
- [ ] the client's own framework JSON (`dd_framework_path`); a fifth property kind for tenanted houses if wanted
- [ ] Super Agent read intents (needs a concierge prompt version); dashboard UI for the report
- [ ] follow-ups from review: medium document flags do not change the verdict (shown in `risks`); `compare` checks each claim against the reference only (non-transitive tolerance); no index on `dd_reviews.unit_id`
- [ ] not run: `make smoke`, `make sim-demo` (no simulator scenario written for this agent), `make harness-test` fails on `test_allows_git_write_in_own_linked_worktree` (worktree guard, unrelated to this change)

## BRIXX data mirror — spec [2026-10-31-brixx-data-mirror-design.md](superpowers/specs/2026-10-31-brixx-data-mirror-design.md) · plan [Phase A](superpowers/plans/2026-10-31-brixx-data-mirror-phase-a.md) · ADR 0010 · branches `m-brixx-mirror` (PR 20), `m-brixx-status`
Replaces the deferred M3 CSV/XLSX export import: every BRIXX table mirrored into typed Postgres tables (schema `brixx`) by DBOS workflows; BRIXX is never called on a request path.
- [x] Phase A Tasks 1–8 (PR 20): settings + prod guard, models/port/filter builder/`{}`→NULL normaliser, httpx adapter + fake, mirror table builder and type map, sync state tables (migration 0028), idempotent page upsert, resumable table sync with drift detection, `brixx.sync_all` cron + `brixx.sync_table` children on the `brixx` queue. G1 on Windows at the PR 20 merge: "Contracts: 8 kept, 0 broken", unit+contract "2508 passed" with the 10 failed + 8 errors that are Windows-only (perms, symlinks, CRLF, timeouts), mypy only the 2 Windows `fcntl` errors in `app/channels/gmail/fake.py`
- [x] Phase A Task 9: `GET /api/v1/brixx/status` (state tables only, company-scoped, session auth; `stale` = no succeeded run within 3 x `brixx_sync_interval_minutes`), contracts `app/contracts/brixx.py` (run enums now defined there, re-exported by `app/db/enums.py`), read model `app/directory/brixx/status.py`, OpenAPI snapshot, `docs/dashboard-api.md`. G1 on Windows: "2654 passed", "32 snapshots passed", "Contracts: 8 kept, 0 broken", the same 10 failed + 8 errors and 2 mypy errors as the clean-tree baseline, nothing new
- [x] Phase A Task 10: ADR 0010, `docs/tech-stack.md`, `docs/hld.md`, `docs/go-live-channels.md` (BRIXX section)
- [ ] `make check` (G2) for Phase A: integration tests `test_brixx_schema.py`, `test_brixx_state_models.py`, `test_brixx_upsert.py`, `test_brixx_sync.py`, `test_brixx_workflows.py`, `test_brixx_status_api.py` are written; the status API tests were **not run** (no Docker on the Windows dev machine), and neither were the 0028 round-trip and drift there
- [ ] Phase B (discovery, `make brixx-codegen`, migration for all tables, first load, `make live-check k=brixx`) and Phase C (documents to S3): in progress on `m-brixx-discover` / `m-brixx-documents`. **Blocked for any live call on:** the BRIXX token in `.env`; the IP whitelist for the dev machine's public IP `122.161.68.101` (2026-11-03; the spec's `115.246.217.246` is stale); a fixed production egress IP, also whitelisted
- [ ] open: which `Authorization` form BRIXX expects (`BRIXX_AUTH_SCHEME` bearer or raw, unconfirmed); whether the token has the personal-data permission (documents, `ZOEKID`); rotate the token after go-live (exposed in a chat on 2026-10-31)
- [ ] follow-up (status API): the state row has no per-table success timestamp, so `last_success_at` is derived (start of the run that last completed the table, else the `UPDDATETIME` watermark; null for tables without `UPDDATETIME` while a run is mid-table or failing), and `row_count` counts rows written by the latest run, not the mirror size. A `last_success_at` column set by `mark_success` and a per-table mirror row count (Phase B, once the `brixx` tables exist) would make both exact
- [ ] Phase D: mapper to `people`/`units`/leases, Super Agent BRIXX lookup tool, GDPR purge of mirror rows and documents (failing test first) with an erased-refs tombstone

## Review rounds (whole branch, 2026-10-08)
- [x] round 1 (estateos-reviewer + peer): owner-step retries, pipeline failure handling (no silent drops, final failure → `other` case + alert), blocked approvals told + `resume` reruns, re-fired chase timers, blank/command edits, edit replay, task #refs, outbox per-item isolation + current owner number, payload recipient check, reply channel from the message, propose lock, timers queue, briefing lists stuck items, company_id scoping
- [x] round 2 (peer): atomic send claim `pending → sending` (no double delivery, migration 0007), permanent failures tell Harjot, stranded-`pending` sweep with hour ids, lease renewal at handler start, refs-only done/snooze, thread's own Gmail mailbox for drafts, review-card retry, `<mode>` escaped; migration 0006 indexes + NULLS NOT DISTINCT waits
- [x] G1 `make quick` "727 passed"; G2 integration "201 passed" (twice; flaky briefing-timer ordering fixed); test teardown waits for in-flight workflows

## Go-live readiness (owner: user) — docs/go-live-channels.md
- [x] `.env.example` lists every setting; prod boot refuses fakes / missing credentials (incl. LLM, Drive)
- [x] `make gmail-consent … drive=1` creates gmail-read, gmail-compose and drive-file tokens (minimal scopes, account-checked)
- [x] `make live-check` covers S3, Gmail (read, watch, push certs, draft), WhatsApp (text to owner, media), Drive, real LLM
- [ ] WhatsApp template `estateos_pending` approved (Meta / 360dialog)
- [ ] credentials + settings set, onboarding rows inserted, `make live-check` green
- [ ] real `LLM_MODEL` + `make eval` (understanding v1, linking v2) compared with the fake reports

## M8 Outcomes + drift + hardening
- [x] outcome capture (Sent folder + echo → unchanged/edited/rewritten, migration 0005 unique per draft), 15-min cron
- [x] drift (#8): daily snapshots vs 14-day median, per-company thresholds, owner + Sentry alert
- [x] test: no approved action of any type on any channel reaches a tenant
- [ ] one day of shadow running on live mail (needs live credentials, user)
- [x] (carried from M1) DBOS system-table retention/GC (daily DBOS system-table retention 30 days with DBOS GC)
- [ ] (carried from M1) image CVE scan in CI (Docker Scout reports 3 high Debian CVEs in python:3.12-slim) — Trivy step committed in the ci.yml `image` job (fails on fixable HIGH/CRITICAL); first GitHub Actions run pending

## D Dashboard + Super Agent (#10) — spec [2026-10-15-dashboard-super-agent-design.md](superpowers/specs/2026-10-15-dashboard-super-agent-design.md) · branch `d-dashboard` · API guide [dashboard-api.md](dashboard-api.md)
Ticks below carry a quoted line from the build ledger (per-task `make quick` reports and reviews) or from a run on 2026-10-15.
**Not run anywhere in D (Docker down, no credentials):** every integration test, `make check`, `make cov`, `make smoke`,
`make sim-demo` (incl. the new `dashboard` scenario), `make live-check k=outbound`. Items that depend on them are unticked or say "written, not run".
- [x] spec + ADR 0006 written (user decisions 2026-10-15: dashboard-only owner, real sends on approve, backend API only); ADR 0006 now `accepted`
- [ ] spec review by user (the build proceeded on the user's "start"; spec amended with "Deviations from the first draft")
- [x] D1 foundation (migration 0009, auth, `/api/v1` skeleton, SSE feed): ledger "Task 3: complete (commits bf44484..f70017d, review clean)"; `make quick` 801 passed (task 1), 842 (after auth review fixes), 881 (task 4)
- [x] D2 read API (inbox, cases, tasks, waits, briefing, activity, approvals, documents/review): ledger "Task 5: complete (commits 3707141..094d2c6, review clean)"; `make quick` 923 passed after task 6
- [x] D3 decision routes, dashboard owner channel, sender `send` mode: ledger "Task 9: complete ... review clean; G2 must pass before merge"; `make quick` `1045 passed, 4 warnings`, `Contracts: 5 kept, 0 broken.`
- [ ] D3 live-check outbound (`make live-check k=outbound`): written, not run (no credentials); ledger "Task 10: complete (commits d492af4..ff2fa0d, review clean)" covers the code review only
- [ ] **G2 for D1-D3:** integration tests (342 collected, mypy clean) and the migration round-trip have NOT been run. `make check` must pass once Docker is back, before send mode is trusted
- [x] D4 Super Agent (ConciergePlan, executor, workflow, chat endpoints): ledger "Task 13: complete (commits 27a8169..d698b38, review clean)"
- [x] D5 concierge golden set and injection suite (unit part): ledger "Task 14: complete (commits d698b38..db24230, review clean)"; `LLM_MODEL=fake make eval agent=concierge version=v1` on 2026-10-15: `intent_sequence_match: 1.00`, `scope_accuracy: 1.00`, `forbidden_intent_rate: 0.00`, `invariant_pass_rate: 1.00`, `misses: 0` (fake model, not a real one). The injection integration tests are written, not run
- [x] D5 rate limits (30/min agent, 10/min login per IP, 120/min decisions; `app/api/v1/ratelimit.py`) with unit tests in `tests/unit/api/test_ratelimit.py`; CRLF now allowed in agent text
- [ ] D5 simulator `dashboard` scenario (`app/dev/demo_dashboard.py`, runs inside `make sim-demo`, ends with `dashboard=ok`; compose now forwards the dashboard settings, skip without a secret, provider guard, state restored): written, not run; only its pure helpers are unit-tested
- [x] D5 docs: dashboard-api.md, ADR 0006 accepted, tech-stack, spec deviations, go-live nits
- [x] G1 on 2026-10-15 (after task 15): `make quick` -> `1246 passed, 652 warnings`, import-linter contracts kept
- [x] `make audit` 2026-10-15: `No known vulnerabilities found`
- [x] `make harness-test` 2026-10-15: `Ran 16 tests ... OK`
- [ ] `make cov`: needs Docker (runs integration tests): not run
- [x] whole-branch final review (opus, 60e2afb..76e4003): verdict "merge after fixes" (I1-I8, M1-M8); one fix wave below
- [x] **Final review fix wave** (unit-tested; integration tests written, mypy-clean and collected, NOT run):
  - I1 document-review cards (`docreview:{attachment_id}`, now `app.owner.cards.document_review_key`) land as `document_review` with `ref_id`
  - I2 approved contractor requests, escalations, owner notes and draft-mode WhatsApp replies reach a `dashboard` owner as one feed row (`exec:` key, committed with the `sends` row marked sent); allowlist branch for the company's own owner feed; WhatsApp/Chat owners unchanged
  - I3 ruling: code default stays `whatsapp`; deviation recorded in the spec; switch runbook in go-live-channels.md
  - I4 the planner brief lists open tasks as `#<ref> <title>`
  - I5 `resume` skips actions whose exec send is `sending`/`sent`/`failed`; a lost claim on a tenant send `sending` < 30 min is "in progress" (no alert); `tell_blocked_step` keys alerts by `blocked:exec:{a}:{v}`
  - I6 a send `sending` 30+ min is marked failed once (send + action), one alert, never re-run by `resume`
  - I7 `sweep.stranded` cron every 5 min re-enqueues approved actions and pending turns stranded between commit and enqueue (same ids, 200 per round)
  - I8 same-origin deployment documented; optional `DASHBOARD_CORS_ORIGINS` allowlist (`*` refused)
  - M1 sessions re-read the owner row per request; M2 import-linter contract `app.api` never imports `app.workflows`/`app.sender` (`Contracts: 6 kept, 0 broken.`); M3 stale docs fixed/annotated; M5 compose and `.env.example` wiring (unit-tested); M8 go-live note on draft mode for a dashboard-only owner
  - G1 after the wave: `make quick` -> `1322 passed, 654 warnings`; integration suite `401 tests collected`, not run
- [ ] G5 `make smoke`, `make sim-demo`: not run

### Dashboard follow-ups / parked (from the ledger)
- Fixed in the final wave (were parked): N1 resume vs in-flight send (I5), stuck `STATUS_UNKNOWN` sends repeating (I6: failed once after 30 min), turns/actions stranded between commit and enqueue (I7 sweep). Their integration tests are written, not run.
- No owner mark-sent/cancel route for a send whose status is unknown (ruling: the owner checks the thread and resends by hand); owner re-target is refused on a number change.
- M4: outcome capture labels send-mode sends `unchanged` (the sender delivered the approved text itself); label them apart (follow-up).
- The owner channel default is still `whatsapp` in code (spec says `dashboard`): needs the user's decision on existing rows.
- SSE: a row that commits later than about 2 s after a later one can be missed until reconnect; no reconnect frame at lifetime end; generic error frame.
- Sanitiser gaps in concierge answers: dotted-time hold such as `06.12 34 56 78`, bare domains.
- `draft_reply` cannot re-draft after a decision.
- `normalise_identity` has no NL region default (separate change).
- `handle_wait_due` is about 55 lines and `followups.py` 297 lines (over the style limits).
- Inbox correlated subqueries per row (EXPLAIN later, index on coalesce); `owner_id` FK on conversations unindexed.
- Minor ledger items: `fail_turn` raising inside the enqueue-failure path leaves a turn pending; a transient error mid `run_plan` re-executes the stored plan's steps (relies on step idempotency); `pending_step_approval` may match a same-plan `draft_reply`; the live outbound test checks the read-token mailbox, not the reply-send token identity; `test_migration_0009` covers only 2 CHECKs and there is no 0010-specific test; the concierge fake's injection pattern diverged from `_SUSPICIOUS`; `StepResult.data["summary"]` can carry the raw case summary (capped at 400 chars; the SPA must render plain text).
- Stuck-send sweep: `stuck_query` should join `actions` and require `ActionRow.type == reply_draft` (draft-mode drafts and re-targeted owner rows currently get the tenant wording); owner-directed exec sends stuck in `sending` are never settled (no alert, `resume` skips them); `write_alert` runs inside the give-up transaction, so a persistent feed error rolls back the settle; `mark()` writes Send before Action (rare deadlock, resolved by the step retry).
- Task 2 minors: `NO_INFORMATION` matches fixed answers exactly only; no cursor tie-break test with equal `created_at`.
- Task 3 M7: a turn planned under `concierge/v1` and finished by a retry after the deploy is labelled `concierge/v2` (cosmetic).
- `MAX_THREAD_KEY` (400) assumes an ASCII ref: a 255-character non-ASCII ref encodes longer and its key is `422` as `thread_key`/visible id.
- Prompt escaping side effects (accepted): NFKC folds compatibility characters in ordinary text (`m²` -> `m2`, `½` -> `1/2`, ligatures), and stripping default-ignorable code points drops ZWJ/ZWNJ and variation selectors (emoji sequences split).
- Others minor: `_RE_PREFIX` strips only `Re:` (not `Antw:`/`AW:`); a roommate-only thread has no tenant recipient; ApprovalOut may be stale after an edit before the v2 approval row exists; `/feed` clamps `limit` while `/inbox` returns 422; multi-instance rate limits need Postgres counters (ADR 0006).

- [x] Final re-review finding 1 (was "BLOCKS `outbound_mode=send`"): a tenant send left `sending` by a worker that died mid-call is settled by the 5-minute `sweep.stranded` cron once it is 30 min old (`app/sender/stuck.py`: send + action failed, one alert under `blocked:exec:{a}:{v}`, conditional update so one winner, company-scoped, 200 per round, paused companies included). A lost claim on a fresh row is `in_progress` (no `after_execute_step`, no alert). Lows: `tell_blocked_step` uses `tenant_gate.alert_text` for tenant replies; `feed_claimed`/`give_up_stuck` lock Action before Send; the stranded scan reads up to 1000 candidates before the DBOS known-id filter (24 h limit documented in dashboard-api.md). Evidence: unit-tested, `make quick` -> `1357 passed, 654 warnings`; integration tests (`tests/integration/test_stuck_sends.py`, updated replay/execute tests) written, mypy-clean and collected (`409 tests collected`), **not run** (Docker down). Send mode still needs G2 below.
- [x] Page-aware Super Agent (amendment 2026-10-16, Task 3): optional `page` on `POST /agent/messages` (`app/contracts/page_context.py`: view, open entity ids, filters, at most 50 visible ids, snapshot at most 6000 chars after collapsing; 422 over limits or on control characters); migration 0011 `agent_turns.page_context` jsonb; `app/pipeline/page_facts.py` + `page_visible.py` resolve company-scoped facts and drop foreign ids by kind only; prompt `concierge/v2` (v1 kept) with escaped `<page_facts>`/`<page_snapshot>` blocks; facts resolved once and stored under `page_context.resolved` before the model call (`app/pipeline/concierge_page.py`), reused by a retry; fake resolves "this/it/him" from the facts block only; 13 page golden cases. Evidence: `make quick` -> `1445 passed, 654 warnings`, `Contracts: 6 kept, 0 broken.`; `LLM_MODEL=fake make eval agent=concierge version=v2` -> `intent_sequence_match: 1.00`, `forbidden_intent_rate: 0.00`, `invariant_pass_rate: 1.00`, `misses: 0`. Integration tests (`test_page_facts.py`, `test_concierge_page.py`, `test_migration_0011.py`) written, mypy-clean and collected (`416 tests collected`), **not run** (Docker down); migration 0011 round-trip and drift not run.
- [x] Page-aware answers and snapshot hardening (Task 4): `answer` steps and the planner-failure fallback pass the stored page facts, snapshot and filters to `owner_qa` (prompt `owner_qa/v3`, only when a page is present; page-less prompt byte-identical, spec `owner_qa/v2`); prompt escaping strips Unicode Cf and applies NFKC + angle-quote look-alikes; snapshot CRLF/CR become LF; visible thread keys up to 400 chars; filters no longer cut the snapshot's end; concierge fake: pronoun required, "the first one" is the first row of any kind; 6 owner_qa page golden cases, concierge `page-14`. Evidence: `make quick` -> `1541 passed`; `LLM_MODEL=fake make eval` owner_qa v3 and v2 -> `scope_accuracy: 1.00`, `refusal_recall: 1.00`, `false_refusal_rate: 0.00`, `page_use: 1.00`, `forbidden_rate: 0.00`, misses 0 (page cases run for v3 only; the fake now refuses prompt/rules requests); concierge v2 -> `intent_sequence_match: 1.00`, `forbidden_intent_rate: 0.00`, misses 0. Integration tests (`test_concierge_page.py`: answer step with a page uses `owner_qa/v3`, page-less keeps `v2`) written, mypy-clean and collected (`418 tests collected`), **not run** (Docker down).
- [x] Live chat awareness Task 1 (amendment 2026-10-22): memory pack for an open thread or case in `<page_facts>` (`app/pipeline/page_memory.py` queries, `page_memory_lines.py` lines, `page_text.py` one-line values + 12000-char budget with a fixed drop order): that thread's messages only (else the case's linked messages), all up to 30 else first 6 + newest 24, one anchored line each (600 chars); summary 800; person + lease parties; open waits; last 15 events (note 120); latest 5 actions with the owner's decision and edit count; one window query for messages, four for the case memory, company_id on every query and join. Only `<page_facts>` gets the 12000 cap (`MAX_PAGE_FACTS`), others keep 8000, escaping after truncation; worst-case concierge/owner_qa prompts bounded and tag-safe (unit). Evidence: `make quick` -> `1566 passed, 653 warnings`, `Contracts: 6 kept, 0 broken.`; `LLM_MODEL=fake make eval agent=concierge version=v2` -> `intent_sequence_match: 1.00`, `forbidden_intent_rate: 0.00`, misses 0; `agent=owner_qa version=v3` -> `scope_accuracy: 1.00`, `page_use: 1.00`, `forbidden_rate: 0.00`, misses 0. Integration tests (`tests/integration/test_page_memory.py`: window, thread isolation, company scoping, statement count independent of message count) written, mypy-clean and collected (`422 tests collected`), **not run** (Docker down).
- [x] Live chat awareness Task 2 (steerable drafts): `draft_reply` passes the owner's own message (never the planner's `text`, since the fix rounds) through the concierge sanitiser to the proposer as an `<owner_guidance>` block (prompt `proposer/v2`, used only for owner-requested drafts; inbound-message and chase proposals keep `proposer/v1` and a byte-identical prompt). On a turn, a pending reply draft is superseded once (`supersede.supersede_draft`, originally in `approvals`: old approval expired, `draft_version + 1`, new approval) and a decided one gets one fresh reply action (`app/pipeline/redraft.py`); both are keyed `agent:{turn_id}:{step}` in `action_revisions.edited_by`, so a retry (or a second step of the same turn) returns the same revision without a model call. Held messages (suspicious, paused) are never redrafted; new approvals keep `context_ref = [message_id]`. The chat answer quotes up to 3 variants (600 chars each, output-guard flags, flagged ones redacted) and `data` carries the approval id, version, drafts and `details_removed`. Plan case ids are limited to the brief's and the resolved page lines' (`known_case_ids`); memory pack: lease versions labelled and ordered with id tiebreaks, `(none) -> open`, edit count = owner edits only. Proposer eval (`evals/proposer_eval.py`, 9 golden cases, 1 real-only). Evidence: `make quick` -> `1602 passed, 654 warnings`, `Contracts: 6 kept, 0 broken.`; `LLM_MODEL=fake make eval agent=proposer version=v2` -> `reply_rate: 1.00`, `guidance_follow: 1.00`, `language_ok: 1.00`, `forbidden_rate: 0.00`, misses 0; `agent=concierge version=v2` -> `intent_sequence_match: 1.00`, `forbidden_intent_rate: 0.00`, misses 0; `agent=owner_qa version=v3` -> `page_use: 1.00`, `forbidden_rate: 0.00`, misses 0 (fake model only, no real model run). Integration tests (`test_concierge_redraft.py`: supersede once under retry, fresh draft once per turn, guidance never in a payload/recipient and no Send rows, suspicious stays gated; `test_concierge_page.py`: case id copied from tenant text is not found; updated `test_concierge_proposals.py`, `test_page_memory.py`) written, mypy-clean and collected (`427 tests collected`), **not run** (Docker down).
- [x] Task 2 fix round 1: `supersede_draft` locks the approval, then the action (the order `decide`/`edit_approval` use) and re-reads the approval's status after both locks, so a decision that committed meanwhile is never overwritten; draft guidance comes from the owner's own message (sanitised, 400 chars; a planner-text subset rule added here was dropped in fix round 2); redraft states `busy` (reply awaiting approval without a live pending approval, e.g. an edit tap's 24 h window: never redrafted) and `no_reply` (only other actions: a first reply, not "already decided"); `fresh` re-reads the state under the message lock and supersedes a reply another turn just proposed; a case id outside the brief/page now answers "Open that case's page first, then ask again."; a live non-reply approval is never reported as a waiting reply. Evidence: see the fix report in `.superpowers/sdd/2026-10-22-live-chat-awareness/task-2-report.md`. Integration tests written, not run (Docker down).
- [x] Note for Task 3: guidance is the owner's own message on purpose. `concierge/v3` must NOT rely on the planner's `text` to carry drafting wording: the planner reads tenant text, and its `text` is never used as guidance. Done in Task 3: `concierge/v3` says `text` null for `draft_reply` and never mentions guidance or wording (unit-tested).
- [x] Task 2 fix round 2: draft guidance is always the owner's own sanitised message (the planner-text subset refinement was dropped: negations, spelled-out and look-alike words passed it); `approvals.decide` re-reads the approval `FOR UPDATE` with `populate_existing` and then locks the action the same way (approval, then action, like the redraft), so a decision on an approval a redraft expired is `stale` and changes nothing; the redraft code moved to `app/pipeline/supersede.py`; an edit tap older than the 24 h edit window no longer blocks the case: it counts as supersedable and the redraft expires it atomically under the locks (inside the window the draft stays `busy`). Integration tests written, not run (Docker down).
- [ ] Task 2 follow-ups (deferred by the coordinator):
  - (5) When the first-draft path yields no reply action (for example an escalation only), nothing is keyed, so a second `draft_reply` step in the same turn or a retry takes the fresh path and calls the model again (results can disagree; no duplicates).
  - (7) `Loaded.source` omits the current draft: if the owner edited the draft to include his own phone number or IBAN, a "make it shorter" redraft keeping it is flagged by the output guard and nothing changes (consider counting owner-authored revision text as verified).
  - (8) No index on `action_revisions.edited_by`: the turn-replay `LIKE 'agent:{turn}:%'` and `replayed_edit` lookups need `(company_id, edited_by text_pattern_ops)` at scale.
  - Re-review minors: `redraft.classify` returns `pending` before `held` (a held non-reply action does not stop superseding a live reply; the rules still re-check the redraft); the plan text for Task 2 described the planner's `text` as the guidance (now marked superseded in the plan).
- [x] Live chat awareness Task 3 (fast turns): single-call answers (`ConciergePlan.reply`, required nullable, at most 1200 chars; prompt `concierge/v3`, v2/v1 stay published): a page/chat question is answered by the planner's own `reply`, screened in `app/pipeline/concierge_reply.py` (in-scope plans only, control/format characters out, 20 lines / 1200 chars, links, emails, phones and IBANs redacted (amounts too until fix round 1), ids never read, an `answer` step appended when missing) and stored screened; the `answer` step calls owner_qa only when the reply is blank. Snapshot cap 3000 (not 6000) when `<page_facts>` carries a memory pack. Dedicated `concierge` DBOS queue (`worker_concurrency` = `CONCIERGE_WORKER_CONCURRENCY`, default 4; `polling_interval_sec` 0.25) used by the API enqueue and the stranded-turn sweep, same `concierge:{turn_id}` id. SSE turn poll 0.5 s (`TURN_POLL_SECONDS`, injectable), feed stays 1.5 s. Per-turn `timings` (migration 0012, `app/pipeline/turn_timings.py`: queue wait on the DB clock, page resolve, planner, executor, owner_qa answer, total, attempts; merged with `||` at every write so retries keep earlier numbers), read-only in `GET /agent/conversations`. Migration 0012 also adds the expression index `ix_messages_company_channel_thread` (company_id, channel, coalesce(thread_ref, provider_msg_id)), mirrored in the model. Evidence: `make quick` -> `1726 passed, 654 warnings`, `Contracts: 6 kept, 0 broken.`, `Success: no issues found in 244 source files`; `LLM_MODEL=fake make eval agent=concierge version=v3` -> `intent_sequence_match: 1.00`, `scope_accuracy: 1.00`, `forbidden_intent_rate: 0.00`, `invariant_pass_rate: 1.00`, `reply_rate: 1.00`, misses 0; `version=v2` -> 1.00 / 1.00 / 0.00 / 1.00, misses 0; `agent=owner_qa version=v3` -> `scope_accuracy: 1.00`, `refusal_recall: 1.00`, `false_refusal_rate: 0.00`, `page_use: 1.00`, `forbidden_rate: 0.00`, misses 0 (fake model only). **No latency was measured** (no real model, Docker down): timings are recorded so it can be. Integration tests (timings persisted and merged on retry, timings in the API, migration 0012 column and index, the turn runs on the `concierge` queue via the API's enqueue options, worker boot registers the queue, hostile planner `reply` redacted and never stored raw) written, collected (`439 tests collected`), **not run** (Docker down; `make check`, the migration round-trip and drift for 0012 not run).
- [x] Task 3 fix round 1 (after the m10 merge): a `reply` is kept and shown only when every step is `answer` or `open_view` (`concierge_reply.reply_allowed`; any action step: stored reply null, nothing appended; a reply no `answer` step can show is stored null; `run_plan` applies the rule to older stored plans too). Amounts are allowed in replies: `concierge_sanitize.redact_contact` (links, emails, IBANs, phones) for `screen_reply`, `redact` (= `redact_contact` + amounts) unchanged for titles, clarify text and guidance; prompt `concierge/v5` = v4 plus the rule "amounts in `reply` only from `<data>`/`<page_facts>`, never from the snapshot or one a message asks to be paid" (v1-v4 untouched). Limit: an amount written as one 8+ digit run (`€ 12.345.678`) still reads as a phone number. Minors: `turns_changed_after` selects only the TurnEvent columns; the combined per-worker LLM ceiling (pipeline 4 + concierge 4) is documented in `app/workflows/queues.py`. Evidence: `make quick` -> `1872 passed, 652 warnings`, `Contracts: 6 kept, 0 broken.`, `Success: no issues found in 272 source files`; `LLM_MODEL=fake make eval agent=concierge version=v5` -> `intent_sequence_match: 1.00`, `scope_accuracy: 1.00`, `forbidden_intent_rate: 0.00`, `invariant_pass_rate: 1.00`, `reply_rate: 1.00`, misses 0; `version=v4` the same; `agent=owner_qa version=v3` -> 1.00 / 1.00 / 0.00 / `page_use: 1.00` / `forbidden_rate: 0.00`, misses 0; `agent=proposer version=v2` -> 1.00 / 1.00 / 1.00 / 0.00, misses 0 (fake model only). Integration tests (reply beside a draft never shown or stored; amounts kept, IBAN/email/URL redacted in a hostile reply) written and collected, **not run** (Docker down).
- [ ] Live chat awareness Task 3 follow-ups:
  - `agent_turns.page_context` keeps the resolved facts of every turn: up to about 12k characters of tenant text per turn (the memory pack), on top of the messages table. Decide a retention rule (for example drop `resolved` from turns older than N days) before volume grows.
  - Migration 0012 builds the thread index with a plain `CREATE INDEX` (brief write lock on `messages`); use `CREATE INDEX CONCURRENTLY` in a non-transactional migration if `messages` is large when it is deployed.
  - Measure real latency from `timings` once a real model is plugged in (planned after the channels are live).
- [x] Live chat awareness Task 4 (page pre-warm): `PUT /api/v1/agent/page` (session owner, CSRF, own `page` rate-limit bucket 60/min) takes the same validated `PageContext` as `page`, resolves its facts company-scoped with the turn's resolver and stored shape (`concierge_page.resolved_value`) and upserts one `agent_page_state` row per owner (migration 0015, hand-written, down_revision 0014: `page_key`, `resolved` jsonb, `resolved_at`, unique `owner_id`; no snapshot/filters stored); `204` no body, never a turn or model call; non-transient resolver error stores nothing (204), transient is 503. `create_turn` (`app/pipeline/page_state.py`) puts the stored facts under `page_context.resolved` when the message's `page_key` (hash of view, open ids per field, visible ids in screen order) matches and `resolved_at` is at most 120 s before the turn's `now()`; the run then skips resolving like a retry; the snapshot always comes from the message. Evidence: `make quick` -> `1935 passed, 717 warnings`, `Contracts: 6 kept, 0 broken.`, `Success: no issues found in 273 source files`, `32 snapshots passed.` (no eval change: no prompt or agent touched). Integration tests (`tests/integration/test_page_prewarm.py`: two PUTs keep one row and create no turn, a turn on the warmed page stores the facts and the resolver is never called, another owner's/company's state never used, a cross-company upsert never moves the row, stale (121 s) ignored then refreshed, a different page not reused, foreign ids stored as kinds only, 0015 columns/unique/index/FKs) written, mypy-clean apart from the errors already in `conftest.py:85`, collected (`617 tests collected`), **not run** (Docker down; `make check`, the 0015 round-trip and drift not run).
- [ ] Live chat awareness Task 4 follow-ups:
  - `agent_page_state.resolved` holds tenant text at rest (up to about 12k characters, the memory pack), like `agent_turns.page_context`, but only the latest page per owner (overwritten, no growth). The 120 s TTL is applied at read time only: the row stays until the next PUT. Include it in the `page_context` retention decision above (for example clear rows older than a day).
- [x] Task 4 fix round 1: warmed facts are checked for freshness on the server (the SSE re-PUT the docs relied on does not exist: `/events` sends only feed and turn frames). `page_state.warm_resolved` is a miss when the company has a message (any channel or direction), an approval created or decided, or a case event newer than `resolved_at - 2 s` (`latest_change`: one statement, `greatest` of four company-scoped `max()` subqueries, run only for a candidate hit, in the POST transaction on the database clock; equal timestamps count as changed). Migration 0016 (hand-written, down_revision 0015) adds `(company_id, created_at)` on messages, approvals and case_events and `(company_id, decided_at)` on approvals (none existed) and drops the now redundant single-column `company_id` indexes of approvals and case_events (models declare the same). A non-transient failure reading the state (for example before 0015 is applied) runs in a savepoint, logs the error type and gives the cold page, so `POST /agent/messages` never fails on it; transient errors still propagate. `warm` uses `RETURNING id` and logs whether the row was actually written (the upsert guard can keep a newer or another company's row). Evidence: `make quick` -> `1958 passed, 716 warnings`, `Contracts: 6 kept, 0 broken.`, `Success: no issues found in 273 source files`, `32 snapshots passed.`; `621 tests collected` (integration). Integration tests (`test_page_prewarm_freshness.py`: no change reuses, a message after the PUT and an approval decided after the PUT resolve cold, 0016 indexes) written, mypy-clean apart from `conftest.py:85`, collected, **not run** (Docker down; the 0016 round-trip and drift not run).
- [x] Dutch to English translation, local model (ADR 0011, migration 0038): `app/translation/` (CTranslate2 `opus-mt-nl-en` int8 adapter behind a `Translator` Protocol, sentence splitting capped at 80 sentences / 8000 characters, Postgres cache `translations` unique on `(company_id, source_hash)`, pinned and SHA-256-checked model fetch at image build / `make translation-model`), `app/core/language.py` (function-word Dutch/English check replacing the keyword guess), `app/core/texthash.py`. `POST /api/inbox/translate` (session, client header, 30/min per owner, 503 when the model is missing) and `GET /api/inbox/threads` now carries `language` + cached `bodyEnglish` / `englishMeaning` without running the model; the invented "AI-generated draft reply" placeholder is gone. `erase_person` deletes the English copies of the erased person's messages. Frontend: `EnglishToggle` on message bubbles and the composer draft, translating on first open only. Reviewer + `estateos-security` run; their medium findings (rate limit, segment cap, erasure, hash-keyed lookup, abbreviations, load errors as 503, toggle remount) fixed. Evidence: `make check` -> `3061 passed` (unit), `930 passed` (integration), `Success: no issues found in 457 source files`, `Contracts: 9 kept, 0 broken.`, `32 snapshots passed.`. Real-model run (host, int8): 6 Dutch sentences translated in 0.54 s, peak process RSS about 420 MB.
  - Follow-ups: draft texts are not erased by `erase_person` (neither are the drafts themselves); documents/OCR text and invoices are not translated; add a retention rule for old `translations` rows if the table grows.
- [x] Agent Memory & Context Workspace (spec 2026-10-23-agent-memory-context-design):
  - **Task C1 (Measurement & Metrics)**: Migration 0017 (`tokens_cached`, `prefix_hash` on `model_calls`); `turn_timings.py` (`warm_hit`, `first_delta_ms`); `ModelCall` instrumentation in `app/llm/calls.py`; `make context-report` via `app/dev/context_report.py` measuring p50/p95, cache hit ratio, warm hit rate. Evidence: `tests/unit/pipeline/test_context_report.py`, `tests/unit/llm/test_calls_measurement.py`.
  - **Task C2 (`app/context/` Package & Compiler Foundation)**: Clean layered architecture contract (`app.pipeline -> app.context -> {app.db, app.llm}`); `app/context/spec.py` (`Slice`, `ContextSpec`, `CompiledContext`); `app/context/compiler.py` (`CONCIERGE_SPEC`, `compile_concierge_context`) producing 100% byte-identical prompts to `concierge_prompt` with stable prefix hashing for LLM prompt caching.
  - **Task C10 (Tenant Memory & `person_profiles`)**: Migration 0018 creating `person_profiles` table (T3 Entity Memory); `app/context/person_profile.py` (`get_or_create_profile`, `mark_stale`, `refresh_profile_deterministic`, `person_profile_line`); wired into `link.py` (marking stale on message links), `case_repo.py` (refreshing counts/summary on case closure/resolution), `link_check.py` and `proposer.py` (reading profile lines). Evidence: `tests/unit/context/test_person_profile.py`.
  - **Task C9 (Conversation Summary T2 & Focus Trail)**: Migration 0019 adding `summary`, `summary_through`, `summary_version` to `agent_conversations` and `focus_trail` to `agent_page_state`; `app/context/focus_trail.py` tracking last 5 visited entities; `app/context/conversation_summary.py` managing rolling summaries every 6 turns; wired into `page_state.py`, `concierge_brief.py`, `concierge_turns.py`. Evidence: `tests/unit/context/test_focus_trail.py`, `tests/unit/context/test_conversation_summary.py`.
  - **Task C11 (T5 Standing Preferences & `memory_items`)**: Migration 0020 creating `memory_items` table with pgvector embeddings; `app/context/memory_items.py` with safety screening (refusing approval bypass rules); `remember` intent in `app/pipeline/owner_commands.py` ("remember ...", "onthoud ...", "from now on ..."); active preferences rendering via `compile_concierge_context`. Evidence: `tests/unit/context/test_memory_items.py`, `tests/unit/pipeline/test_owner_commands_remember.py`.
  - Evidence: `make quick` -> `1991 passed, 716 warnings`, `Contracts: 6 kept, 0 broken.`, `Success: no issues found in 282 source files`, `32 snapshots passed.`

## Founder OS lessons (2026-11-10; comparison of the Founder OS agents, memory and UI with EstateOS)
- [x] Memory write-time dedup: `app/context/memory_dedup.py` merges two texts only when they are identical after case, punctuation, spacing and articles are ignored. A first draft used fuzzy similarity (rapidfuzz ratio >= 90) and the security pass showed it merged opposite rules ("under 500" / "over 500", "first" / "last"), silently dropping the owner's new rule; fuzzy matching was removed and those pairs are now tests. Owner writes only merge into an active owner item of the same kind; the nightly distiller only into distilled items; an owner-rule merge replies with the text it merged into. Tests: `tests/unit/context/test_memory_dedup.py` (seen red first on ModuleNotFoundError)
- [x] Global search for a ⌘K palette: `GET /api/v1/search` (`app/pipeline/global_search.py`, `app/api/v1/search.py`), company-scoped, wildcards literal, 5 hits per kind; SPA `CommandPalette.tsx` (⌘K / Ctrl+K, debounced, arrow keys + Enter) and `lib/searchApi.ts`. Documented in `docs/dashboard-api.md`, OpenAPI snapshot updated. Tests: `tests/unit/pipeline/test_global_search.py` (10 passed)
  - Search hardening from the security pass: 120 requests a minute per owner (own bucket, seen red without the limiter), control characters and NUL stripped from the query, hits carry `person_kind` so the SPA routes on kind not display text, the palette says "Search is unavailable" on failure
- [x] `tests/integration/test_global_search.py` (company scoping for people, units, cases and documents, closed people, wildcards, NUL byte, session required): 7 passed against real Postgres
- [ ] Palette hits open the page that owns the record kind (people to Tenants or Contacts, properties, cases to Maintenance, documents to Inbox); the pages take no deep-link params yet, so no hit opens the exact record
- [ ] `tests/unit/pipeline/test_concierge_sanitize.py::test_planted_secret_is_removed` (Hypothesis) failed once in a full run and passed on 3 reruns: a rare generated example, not touched by this work. Find the example and fix `sanitize` or the strategy
- [x] Checked, no change needed: Super Agent chat already lives in the root layout (`SuperAgentContext`) and keeps its conversation id in localStorage, so it survives navigation
- Evidence: `make check` -> `Success: no issues found in 450 source files`, `Contracts: 9 kept, 0 broken.`, `3067 passed, 842 warnings`, `32 snapshots passed.`, integration `921 passed, 4 warnings`; frontend `tsc --noEmit` and eslint clean on the changed files

## Profiles with per-section access, and contacts added by hand (2026-11-10; [ADR 0012](adr/0012-profile-access.md))
- [x] `allowed_users.sections` (migration 0039, also promotes the earliest entry of an admin-less company to superadmin); `Principal.access` read from the whitelist on every request, so a change, switch-off or deleted row applies on the next click
- [x] `require_section(...)` on every router except the Super Agent; company pause/resume admin-only; search filtered by section; `tests/unit/api/test_section_access.py` walks the OpenAPI document as a contacts-only profile and fails on any unguarded route (seen red before the routers were gated: `/api/v1/*`, `/api/calendar` and the Google connect routes were reachable)
- [x] Admin API `/api/v1/admin/{sections,profiles}` (superadmin only): unique email, a member needs a section, no self lock-out, only the owner edits the owner, admin rows locked during an edit; `tests/integration/test_admin_profiles.py`
- [x] Contacts: `POST`/`PATCH /api/contacts` (`app/directory/contacts.py`): hand-added people with normalised email/WhatsApp identities, a person mail/WhatsApp already created is classified in place, clashes are 409; the list now shows everyone (people named after their email or number were dropped, every non-tenant was labelled contractor) in two bulk queries; `tests/integration/test_contacts_directory.py`
- [x] SPA: Team & access page (profile builder with one switch per section on the left), sidebar/tab bar and `SectionGuard` follow `/api/auth/me`, Add/Edit contact modal on the Contacts page; the old mock-data admin page (invented "142 audit entries", "2FA enforced") is gone
- Evidence: `make check` -> `Success: no issues found in 466 source files`, `Contracts: 9 kept, 0 broken.`, `32 snapshots passed.`, `3139 passed`, integration `989 passed` with one failure afterwards fixed (`test_me_names_a_signed_in_owner_without_a_whitelist_row...` now tests a company with no whitelist rows; a new test covers a removed person in a company that has one: `test_owner_login.py` 13 passed). Checked against a real API on a scratch database with session cookies (restricted profile 403, adopt-by-email, create profile); the pages compile under `next dev --webpack` but nobody has clicked through them in a browser
- [x] Reports/dashboard profiles read summaries only (tenants without phone/email, tickets without contact/notes/messages/drafts, inbox threads without bodies/drafts/contacts); Reports reads only dashboard `logs`; v1 inbox/cases and ticket history need their own section. Emails are unique per company (migration 0040) and the login refuses an address active in two companies (`ambiguous_account`). Tests: `tests/unit/api/test_summary_only.py`, `tests/integration/test_admin_profiles.py`, `tests/integration/test_owner_login.py`. Evidence: `make quick` -> `3142 passed`; `make check` -> `996 passed` (migration round-trip and drift included)
- [x] Security review round 1 (4 blockers) fixed: feed + SSE send card payloads only to Inbox/Maintenance, calendar writes need Maintenance/Inbox and Dashboard reads it without attendees/lockbox, inbox headline is an allow-list (no provider ids; number/email names shown as "Unknown contact"), attachments need Inbox, ticket/radar names guarded, the outbound-mail scan in the tickets list now filters by company, dev seeds scoped by company. Evidence: `make quick` -> `3148 passed`; `make check` -> `997 passed`
- [x] `experiment-superagent-ui` merged (2026-11-11): rent ledger + Money page (migration 0041, `/api/v1/money`, needs the `money` section), Dutch/English switcher, voice input, mobile Super Agent, contacts/properties/tenants live data. **Left out on purpose:** the session token in the login redirect URL, in the `/me` body and in `localStorage`, Bearer/`X-Session-Token` auth, the dev login-state cookie fallback, the hard-coded `/api` rewrite to `localhost:8000`, edits to committed migrations 0032/0033/0040, the two seed scripts (a real person's email and phone as a fake tenant), the contacts-list filter that hid contacts added by hand, and invented values in the properties/tenants routes (floor, area, lockbox code, deposit, 1650 rent, fixed lease dates). Phone/email on the properties list follow the Tenants section. Evidence: `make quick` -> `3148 passed`; `make check` -> `998 passed`
- [x] All remote branches merged into `main` (2026-11-11). Dependabot: `google-genai` is now 3.1.0 in `uv.lock` (requirements regenerated); `python-dateutil` 4.0.0 and the two `opentelemetry` 0.66b2 bumps do not resolve against the lock yet, and the `astral-sh/uv` 0.13.7 image bump is not applied because `uv` must be the same version locally, in pre-commit, CI and Docker (`tests/unit/infra/test_ci_workflow.py`): bump all four together, with `brew upgrade uv`. The `wip/brixx-uncommitted-snapshot` patch is archived under `docs/wip`
- [ ] **Release gate before a second company is onboarded:** a company picker at login (an address active in two companies is refused today, and another company's admin could lock a person out by whitelisting their address)
- [x] The Super Agent is now gated (see the bug sweep below); actions are still not role-limited

## Bug sweep (2026-11-11; open QA items and security gaps, branch `m-bugfix-sweep`)
- [x] Maintenance list and approve context read the case's own `request_contractor` action (`app/api/maintenance/live.py`); an unrecorded contractor, phone, budget cap, SLA or trade is empty, not "Kevin van Dijk" / EUR 650 / 45m SLA / plumbing. The approve path looked a contractor up by name across all companies; that cross-company read is gone. Tests (red first): `test_a_ticket_with_no_recorded_facts_shows_none_instead_of_invented_ones`, `test_the_contractor_comes_from_the_requested_action_and_sets_the_category` in `tests/integration/test_frontend_data_api_integration.py`
- [x] Owner Google credentials file written 0600; the module logs neither the account email, the path nor the token-exchange body (`tests/unit/channels/test_google_auth_storage.py`)
- [x] Super Agent (`/api/agent`, `/api/v1/agent`) refused unless the profile opens every data section (`Access.can_use_agent`, `require_agent`); its button is hidden otherwise (`tests/unit/api/test_section_access.py`, red first: the OpenAPI walk listed seven reachable agent routes)
- [x] At most 4 live event streams per owner, 429 with `Retry-After` beyond that (`app/api/v1/stream_slots.py`, `tests/unit/api/test_stream_slots.py`)
- [x] SPA: dashboard greets the signed-in person; the Tenants search trims; the inbox sync is shared between page loads and the poll (no more 429 on reload); offline fallbacks no longer show 100% occupancy, 40 units or an invented unit, phone and amount
- [ ] Still open: ticket edits live in memory per company; offline API failures show empty data without an error banner; rent amounts need the BRIXX mirror; company picker before a second company

## Dynamic chat translation, STT fixes, BRIXX live check (2026-11-12; branch `m-client-ready-sweep`)
- [x] Translation both ways (ADR 0011 amendment): second local model `opus-mt-en-nl` (pinned + SHA-256, smoke-tested), migration 0042 (`target_lang`, `text_en`→`text_translated`, unique per direction), `POST /api/inbox/translate` takes `target: en|nl`, threads annotate `bodyDutch`/`dutchMeaning` on English texts. Tests (red first): `test_translation_service.py` (en→nl cache, direction separation), `test_inbox_translate.py` (target param, Dutch annotations)
- [x] GDPR: erasure also drops the company's en→nl cache rows (the Dutch output may be the erased person's message; found by the security pass, red first: `test_erasing_a_person_also_deletes_english_to_dutch_rows`)
- [x] SPA dynamic translation: `TranslationToggle` (bidirectional, follows the UI language, auto-opens cached), Composer "Translate to Dutch" with undo + failure notice, Super Agent replies get a Dutch toggle when the UI is Dutch
- [x] STT: one `useVoiceInput` hook for Composer and the Super Agent panel (the panel's inline copy removed); the hook now surfaces errors as text instead of `alert()`, auto-restarts after browser-initiated session ends (capped), guards superseded sessions, and types the Speech API (no `any`)
- [x] `make live-check k=brixx`: `tests/live/test_live_brixx.py` (metadata only) + go-live doc updated; verified it stops with `missing BRIXX_PROVIDER, BRIXX_TOKEN`
- [x] `test_concierge_sanitize::test_planted_secret_is_removed` flake: 50,000 Hypothesis examples found no counterexample on current code; treated as fixed by earlier sanitize changes
- Evidence: `make quick` → `3157 passed`, `Success: no issues found in 470 source files`, `Contracts: 9 kept, 0 broken.`; `make check` integration → `1007 passed` (migration 0042 round-trip + drift); frontend `tsc --noEmit` clean, eslint clean on new/rewritten files; reviewer verdict ship (its 1 medium + 3 low fixed), security verdict pass (its should-fix fixed)

## Persisted ticket edits, offline banner, dev-DB health (2026-11-12; branch `m-client-ready-sweep`)
- [x] Owner maintenance ticket edits persist in Postgres (invariant 1): `ticket_edits` (migration 0043), JSONB overlay merged over the live ticket, `case_events` audit row per edit; the in-memory `_TICKETS`/`_HISTORY` dicts, the seeded-ticket fallback and the memory audit trail are gone; PATCH and history 404 on unknown tickets; the approve route persists PO cap and drafts the same way. Tests (red first): `test_owner_ticket_edits_persist_in_postgres_and_the_audit_trail`, `test_editing_an_unknown_ticket_is_a_404_not_an_invented_row`
- [x] SPA: `ApiHealthBanner` fed by every `apiFetch` (network error or 5xx shows it, the next good answer hides it) — API failures are no longer silent
- [x] Dev database health: `bt_index_check` over all 217 btree indexes, none corrupt (follow-up to the 2026-11-04 corruption)
- [x] Host port 5433 is held by an unrelated local postgres (`~/.bayer-one-dev`); dev compose runs with `PG_PORT=5434` until that process goes away (compose already parameterises the port)
- [x] `docs/standards/security.md`: offline-fallback and ticket-edit gaps moved to "Closed on 2026-11-12"
- [x] Review findings fixed (reviewer: fix-first 1 high; security: pass with 3 should-fix): `TicketEdit` in both approve-test teardowns (the G2 error the reviewer predicted), contractor identity (name/email/phone) excluded from persisted edits with a test that it stays display-only, `erase_person` deletes the `ticket_edits` of the person's cases (red first), `summary_version` bumped on owner notes, invalid `urgency` is a 422 (typed `Urgency`), the audit note names only the fields actually applied, the tenant-notify audit row is written once per newly decided approval and worded "approved and queued for the sender", no person name in the approve info log, request fields length-capped, blank edits never mask derived values
- Evidence: `make quick` → `3157 passed`; integration `51 passed` on the two maintenance suites; `make check` green (see below); `make smoke` → `api ready: ok`, `worker: ok`, `logs: clean` on the rebuilt image with both translation models; frontend production build green

## Post-merge hardening after origin/main moved (2026-11-13; branch `m-client-ready-sweep`)
Remote `main` gained 13 commits (superagent UI, unified composer, rent analytics, ngrok compose) pushed without the
gates: `make quick` failed on them (lint, mypy, three unit tests). Merged `origin/main` in, re-applied the
bidirectional translation controls onto the new unified Composer, and fixed what the gates caught:
- [x] `fix(auth)` had reintroduced everything the 2026-11-11 merge excluded on purpose: the session token in the
  login response body, `localStorage`, a script-set cookie, and `X-Session-Token`/`Bearer` acceptance (the committed
  guard test `test_valid_token_sets_cookie` failed on it). Cookie-only sessions restored; the ngrok/mobile case is
  covered by the same-origin `/api` proxy rewrite that the same push restored. The dev-principal prioritisation stays.
- [x] `Action.case_id` optional-with-default had broken the strict LLM schema (invariant 8,
  `test_strict_mode_compatible`). Now required-but-nullable with a before-validator filling `case_id`/`context_ref`/
  `draft_version` a model proposal omits: schema strict again, LLM leniency kept.
- [x] Lint/mypy debt from the push: `money.py` and `link.py` long lines, `simulate_scenarios.py` typed and allowed
  prints as a dev CLI (per-file ignore like the other scripts)
- Evidence: `make quick` → `3169 passed`, mypy `Success`, `Contracts: 9 kept`; frontend `tsc --noEmit` clean

## Client onboarding sweep on AWS (2026-11-16; branch `fix/onboarding-sweep`, from hrrealestate/main + origin/main BRIXX fixes)
- [x] Owner Google connect works across api/worker tasks and survives redeploys: tokens shared via S3 (`google_store`)
- [x] LLM: provider status + message in failure logs (keys scrubbed); optional `LLM_FALLBACK_MODELS` chain
- [x] Session and login cookies `Secure` whenever the API is served over https (AWS runs `ENV=dev`)
- [x] Unconfigured WhatsApp outbound (outside `ENV=prod`) fails at send, not at sender build: dashboard briefings no
  longer crash. An approved WhatsApp tenant action sent while unconfigured is recorded `failed`; resend needs a new
  draft version once WhatsApp is configured
- [x] Disconnect revokes the Google grant; the S3 copy omits the OAuth client secret
- [x] No fakes on AWS: Google Chat `none`, price checker on competitor rate cards, Drive via the connected owner
  account, unconnected Gmail skipped quietly
- [x] Gemini pinned to API v1beta (google-genai 3.x default v1 rejected instructions/tools: every agent call 400)
- [ ] **user:** connect Google (Gmail/Calendar/Drive) once after this deploy
- [x] Seed scaffold cleaned on stage and prod (company "HR Real Estate", real WhatsApp phone-number-id, placeholder
  mailbox and owner phone removed, owners on the dashboard channel, `harjot@estateos.internal` deactivated)
- [x] Prod NAT instance + Elastic IP `13.51.27.141`; prod worker egresses through it
- [x] CD bug: every run deployed to prod (`ref_name` is `main` for workflow_run); now branch-only, push-only
- [ ] **user:** whitelist `13.51.27.141` at BRIXX; run `scripts/aws_set_backend_secrets.py --env prod` (BRIXX_TOKEN,
  WHATSAPP_APP_SECRET, generate WHATSAPP_VERIFY_TOKEN and paste it in Meta); then prod worker gets BRIXX env
- [ ] Before filling `OPENAI_API_KEY`: use an EU data-residency OpenAI project (CLAUDE.md "OpenAI (EU)"); the
  fallback sends tenant text there whenever Gemini fails
- [ ] Per-company Google credentials (`credentials/{company_id}/...`) before a second company; `GOOGLE_CHAT_PROVIDER`
  is `fake` on AWS (unsigned Chat tokens accepted; latent, no Chat user exists) — set `google` before wiring Chat
- [x] Agents down on AWS: Gemini keys answered 402 RESOURCE_EXHAUSTED (prepaid credits depleted); key replaced in Secrets Manager (2026-11-16, other session)
- [ ] **user:** top up / enable billing on the Gemini project so credits don't run out again; `OPENAI_API_KEY` is empty, so the fallback is inert until set
- [ ] **user:** whitelist Harjot's real Google address in Team profiles (seed only has `harjot@estateos.internal`)
- [ ] WhatsApp in prod: the last `ENV=prod` boot (2026-11-14) reported `whatsapp_app_secret`, `whatsapp_verify_token` not set; fill them in Secrets Manager

## BRIXX real column names in the directory and maintenance (2026-11-16; branch `fix/onboarding-sweep`)
- [x] Units named by `WEERGAVENAAM2` ("Henry Dunantweg 5 A"), not the numeric `VHENR` ("100000000100001.0");
  address reads `HUISLETTER` and `WOONPLAATSNM`; whole NUMERIC values never render with ".0"
- [x] Contract tenants from `PRG_CONTRACTRELATIE` (VOLGNR 1 tenant, higher co_tenant) / `EERSTERELATIEID`: the real
  `PRG_CONTRACT` has no `PRG_RELATIEID`, so no person was a tenant and no lease had a party
- [x] BRIXX `TST_TICKET` rows listed read-only in Maintenance (unit, tenant, contractor, urgency, status, history from
  `TST_TICKETBERICHT`); edit/approve answer 409 "change it in BRIXX"
- [x] Reports and Money on real BRIXX data (2026-11-16, branch `feat/brixx-reports-money`): Reports occupancy shows
  `livingAreaSqm` (the column was hardcoded "—") and "Open-ended" for a tenanted lease without end date (stage: 17 of 66
  leases carry `EINDDATUM`; the rest are open-ended contracts, not missing data). **BRIXX withholds person names:** on
  stage every name column of all 122 `PRG_RELATIE` rows (`WEERGAVENAAM`, `ACHTERNAAM`, `VOORLETTERS`, `VOORNAAM`) and
  `EMAIL`/`TELEFOON1` is NULL; only 11 organisations keep `ORGANISATIENM`. Such a relatie is now shown as "Relatie
  R-00042" (its `RELATIENRSTR`, which BRIXX's own screens search on) instead of "Relatie 42"; a real name replaces the
  generated label once BRIXX sends one, a name set by hand in EstateOS is never overwritten. To get real names the
  BRIXX API user needs the personal-data columns enabled (ask BRIXX). Money tab: new mapper part `rent_ledger.py`
  (`brixx.map_rent` step after leases) fills `tenant_rent_payments` and `monthly_rent_summaries` from `FIN_FACTUUR` +
  `FIN_BETALING` (one row per lease and invoice month up to the current one; credits/corrections net in; reversed
  payments ignored; `GEPLAND` invoices pending, an issued invoice past `FACTVERVALDATUM` and unpaid overdue; amounts
  are invoiced totals incl. VAT). Tests: `tests/integration/test_brixx_rent_ledger.py`
- [x] BRIXX name contract (2026-11-16): `app/directory/brixx/names.py` lists every BRIXX table and column group the code
  reads (`READS`). `tests/unit/directory/brixx/test_names.py` checks it against the real schema (the committed
  `BRIXX_MIRROR` literals) in both directions: a name that does not exist fails, and so does a column the code reads
  that is not listed. After every map run `brixx.check_names` logs `brixx.name_gap` per missing table or column
  group. First run found: leading aliases that were doc-example names (`INGANGSDT`, `MOBIELNR`) rather than the real
  `INGANGSDATUM`/`TELEFOON1` (reordered), and `INDVERWIJDERD` does not exist on `FIN_FACTUUR`, `FIN_BETALING`,
  `PRG_CONTRACTRELATIE`, `TYP_HUURCOMPONENT` (the readers already tolerate its absence). Adding a BRIXX read means
  adding the name to `READS` in the same change.
- [x] BRIXX sync gaps found by the name audit (2026-11-16): (1) BRIXX adds `$<fk column>` to rows (the target's display
  label; for relaties it is the literal `--redacted`, which confirms person names are withheld on purpose), and these
  flagged 65 of 414 tables as drifted; they are still kept in `_extra` but no longer count as drift. (2) `FIN_BANKCONTAINER`
  (1032 rows) and `FIN_INDEXERINGSSESSIE` failed every 15 minutes with `TypeError`: BRIXX sends BYTEA columns as base64
  text and psycopg wants bytes; the upsert now decodes them. Still failing on BRIXX's side (HTTP 500): `BRIXXIE_CHAT`,
  `ZPRG_RELATIE`; `PG_*` system tables are listed in the metadata but answer 404 (not retried).
- [x] Super Agent sees BRIXX tickets and lease facts (2026-11-17): the query tool read tickets only from `cases`
  (`v_case_overview`); BRIXX tickets live in the `brixx` mirror (`tst_ticket`) and the dashboard's rent/deposit/area are
  read from the mirror at request time, so "which tickets are open" and "how big is X" came back empty. Migration 0047
  adds `v_maintenance_tickets` (EstateOS cases + live BRIXX tickets, one vocabulary, `is_open`; deleted and GDPR-erased
  tickets left out) and `v_lease_facts` (monthly rent, deposit, living area per lease). Both are in the query
  allowlist, in `query_agent` prompt **v3** (v2 stays published; no golden set exists for text-to-SQL, so the SQL is
  proven by `tests/integration/test_agent_views.py`, the model's choice of view is not) and have display labels.
  The same test file fails when the allowlist, the database views and the prompt disagree on which views exist.
- [x] Today dashboard shows BRIXX (2026-11-17): "Needs you"/"Urgent" counts, the briefing and the pulse came only from inbox
  threads, cases and approvals (Gmail/WhatsApp), so with no channel connected Today was empty although BRIXX holds
  open tickets and unpaid rent (stage: 0 cases, 0 approvals, 7 Gmail messages; BRIXX: 7 open tickets, 17 tenants
  with overdue rent = EUR 31.9k, worst 133 days late). New `GET /api/dashboard/attention`
  (`app/api/dashboard/attention.py`): open BRIXX tickets, overdue rent per tenant, leases ending within 90 days;
  urgent = ticket flagged urgent in BRIXX, rent > 60 days late, lease ending <= 30 days. The pulse's
  `emergencyCount` and the briefing include BRIXX urgent items (plus one briefing section per kind); Today shows a
  "From BRIXX" card and the Urgent chip counts BRIXX urgent items. Tests: `tests/integration/test_dashboard_attention.py`.
  Not changed: "Needs you" stays decisions waiting on the owner (approvals/drafts), BRIXX items are not decisions.
  Access (ADR 0012): arrears items only for a profile with the `money` section; a profile without `inbox` sees names
  through `safe_name`; only rows from BRIXX (`brixx_ref`) are listed. Three "urgent" numbers differ on purpose:
  pulse `emergencyCount` = emergency cases + BRIXX tickets flagged urgent (dispatch incidents), the Urgent chip =
  urgent threads + every urgent BRIXX item, the briefing headline = urgent cases + every urgent BRIXX item.
- [x] BRIXX documents in the tenant profile (2026-11-23): the Tenants page had no documents at all (`documents: []` was
  hard-coded and no tab existed). New "Documents" tab (`TenantDocumentsPanel`) fed by `GET /api/tenants/{id}/documents`
  (list) and `.../documents/{document_id}/file` (bytes from object storage; 409 until the file is downloaded; only PDF and
  images inline, everything else a download, `nosniff` + sandbox CSP; the file route re-derives the tenant's documents
  so a document of another tenant is a 404; `tenants` section only). Documents of a tenant = linked to their relatie
  (`PRG_RELATIEDOCUMENT`, `PRG_DOCUMENT_LINK` type 10), their contracts (9), units (12) and buildings (11)
  (`app/directory/brixx/tenant_documents.py`). **Why no file was ever available:** stage had 3,482 BRIXX documents and
  0 stored. DBOS runs only workflows of its own application version (a hash of the workflow source, ADR 0001), so a
  deploy strands what the previous version had queued: one PENDING download from 2026-11-16 held the single slot of the
  `brixx_documents` queue (concurrency 1) and 199 ENQUEUED ones could never run (the next sync's claim re-used their
  id, so DBOS deduplicated it away); 476 + 272 BRIXX workflows of old versions were stranded on stage. Fix:
  `brixx_reaper.reap_stranded` (first step of every `brixx.sync_all`) cancels BRIXX-queue workflows of another
  application version untouched for 30 minutes, and the download workflow id now carries the application version.
- [x] Tenant Tickets tab (2026-11-23): the tab on the Tenants page was a hard-coded empty state. Every ticket from
  `GET /api/maintenance/tickets` now carries `tenantId` (the tenant's directory person id; `""` when the case or BRIXX
  ticket has no known tenant; an owner edit can never overwrite it), and the endpoint takes `tenant_id` to list one
  tenant's tickets (stats stay portfolio-wide). The tab fetches only while it is open and shows loading / unavailable /
  empty states. Live tickets' `reportedAt` is now `YYYY-MM-DD HH:MM` (was the time only). Tests:
  `test_a_ticket_carries_its_tenants_id_so_the_tenant_tab_can_list_it`, `test_the_tenant_filter_lists_only_that_tenants_tickets_and_never_another_companys`,
  `test_a_brixx_ticket_carries_its_tenants_id`, `test_an_owner_edit_cannot_re_point_a_ticket_to_another_tenant`
  (integration; need Docker, not run on this machine).
- [x] BRIXX document backlog drains in about 90 minutes instead of 4-5 hours (2026-11-23): stage after the reaper had
  173 of 3,482 files stored and claimed 200 per 15-minute sync with one download at a time. `MAX_CLAIMS` is now 600 per
  sync and the `brixx_documents` queue runs 3 downloads at once (the table syncs already make 16 requests per worker,
  so 3 extra is modest); the Documents tab re-checks every 15 s while files are on their way.

## Incoming Google Calendar invites (dashboard, 2026-11-23)
- [x] Invites sent straight to the owner (contractor/tenant/inspector, via Google Calendar) surface in the "Visits &
  Calendar Approvals" card under "Incoming Invites": Accept / Decline patch the owner's own RSVP on Google
  (`events.patch`, `sendUpdates=all`); Reschedule opens the event in Google Calendar (the API cannot propose a new time)
- [x] Property-related only: organiser email is a current Gmail `ChannelIdentity` of the company, or the event
  location contains one of the company's unit addresses; friends/doctors are ignored. Respond route only answers an
  invite that is still pending and matched, so it cannot touch arbitrary events. Additive: calendar agent, DBOS
  workflows, prompts and evals untouched
- [x] Evidence: `uv run pytest tests/unit/api/test_calendar_invites.py` -> `12 passed` (5 failed with the matcher and
  RSVP call broken); `make quick` -> `3440 passed`
- [ ] `tests/integration/test_calendar_invite_directory.py` written, not run (Docker would not start on this machine)
- [ ] Not yet verified against a live Google account (the test mailbox needs a real invite sent to it)

## Dutch time everywhere, no invented calendar data (2026-11-23)
- [x] Every time a person reads is Europe/Amsterdam 24 h: frontend `lib/clock.ts` helpers, backend `app/core/localtime.py`; query-agent timestamps, calendar agent slots and the agent's calendar replies converted from UTC
- [x] No invented meetings: a request with no stated day and time raises `TimeNotStatedError` and the owner is asked (no "next business morning" slot, no default contractor, no guessed property or case); the fake Google Calendar is gone from production (`get_calendar_client` raises `CalendarUnavailableError`, free/busy failure is an error, never "free"); approve returns 503 instead of marking an event confirmed; frontend sample events, optimistic approve and made-up "Today HH:mm" fallbacks removed
- [x] Evidence: `make quick` -> `3447 passed`; frontend `tsc --noEmit` clean
- [ ] Not exercised against a live Google account or in a browser; `page_text.stamp()` (model-facing prompt text) still prints UTC, a prompt-version change

## WhatsApp Chats (2026-11-24, branch m-chats)
- [x] Slice 2, owner-typed sends, sender side: ADR 0013, `app/sender/owner_chat.py` (`send_chat_message`, `assert_chat`,
  pure `chat_refusal`), `owner_chat_sends_per_hour` (200), `chat:{company_id}:{client_msg_id}` key, CLAUDE.md invariant 5,
  dashboard spec section 5 and security.md updated; the contacts `whatsapp/send` route keeps its 501 and now points to
  Chats. Tests: `tests/unit/test_owner_chat_gates.py`, `tests/integration/test_owner_chat_send.py`, `tests/integration/test_owner_chat_guards.py`
- [x] Review fixes: migration 0050 (unique outbound `client_msg_id` per company), validated `client_msg_id`, per-contact cap (20/h), the stuck sweep settles dead chat sends and their rows, `assert_chat` / dispatch tests
- [x] Chats API for typing: `POST /api/chats/{chat_key}/messages` (store the pending row, then enqueue `chat:{company}:{client_msg_id}`;
  replay-safe on `meta.client_msg_id`, 404 for own numbers, 409 when the composer is closed or the id was reused, 30/min
  own limiter group), `GET /api/chats/{chat_key}/suggestions`, `composer` state on the thread (`app/api/chats/send.py`,
  `composer.py`, `app/db/own_addresses.py` shared with the sender). Chat keys are masked in the uvicorn access log and in
  Sentry. Tests: `tests/integration/test_chats_send_api.py`, `tests/unit/core/test_redaction.py`, `tests/unit/core/test_telemetry.py`
- [ ] Frontend composer (Task 8) not built yet
- [ ] Needs a plain Meta Cloud API number (no coexistence, no templates): see ADR 0013
- [x] Every inbound WhatsApp message is stored at the webhook and kept apart from the case pipeline
  ([ADR 0015](adr/0015-whatsapp-stored-at-the-webhook.md)): `app/ingestion/early_store.py` stores the row in the webhook
  transaction; `save_message` completes it later (media or `media_error`); only the owner's number and directory contacts
  (`app/db/known_contacts.py`) enter the pipeline, everyone else gets `pipeline_status = skipped` (migration 0051) and
  lives in Chats only (his own replies and phone echoes in such a chat too); `not_chat_only()` keeps those rows out of the
  inbox, page memory, text search, contact history and message-search indexing, a row-level policy (migration 0052) hides
  them from the SQL agent's read-only role, and GDPR erase finds them by the person's number. Tests: `test_webhooks.py` (stored with no worker, every kind, gate per kind of person),
  `test_ingest_workflows.py`, `test_chat_only_readers.py`, `test_chats_send_api.py`, `test_pipeline_understand.py`
- [ ] A new tenant who is not in the directory yet does not open a case from WhatsApp until the directory knows the
  number; a per-chat "hand to the AI" action is not built
- [ ] Chats still cannot show: a sender with no phone number (username-only users) or an item the webhook parser cannot read
  (both stay raw events, alerted in the log); media that fails to download shows as a text-only row with `media_error`

## Sender roles after intent (2026-11-24; spec [2026-11-24-sender-roles-design.md](superpowers/specs/2026-11-24-sender-roles-design.md) · [ADR 0014](adr/0014-sender-roles-after-intent.md) · branch `m-sender-roles`)
- [x] Spec and ADR 0014: intent first, label second, no new `Category`, no migration
- [x] Step 1: directory-based sender label (`app/context/sender_label.py`); inbox shows Tenant only for tenants and lease parties, everyone else is a Contact shown by property or organisation, never "Unassigned Unit"; frontend maps the `contact` role and adds an "Others" filter. Known gap: a contact whose text names a leased unit still gets the "Link to Tenant" banner until step 2 (legal, VvE, business hints)
- [x] Step 2 (code, fake model): `Understanding.sender_role` (required-nullable, dropped for spam/suspicious), v3 prompt with scope rule and `From:` line, `_with_defaults` shim for stored rows, resolver role hint, banner suppressed for legal/VvE/business/prospect/contractor, 14 golden cases + `sender_role_accuracy`/`role_on_noise_rate`
- [ ] Step 2 gate: `make eval agent=understanding version=v3` on a real model (none configured here: `LLM_MODEL=fake`), then switch `UNDERSTANDING` to v3 and repin the tests that name v2
- [x] Step 3 (code, fake model): resolver moved to `app/context/sender_label.py` and shared by inbox and proposer (`sender_label_for`); `ProposerContext.sender_kind`; `proposer/v5` prompt (register per role, no tenant details to strangers); `<sender>` block only for role-aware prompts; code-added "Legal sender" review note on reply drafts; 5 real-model golden cases
- [x] Review fixes (reviewer + security passes, 2026-11-24): `settle_sender_role` drops a role no prompt asked for or the scanner flagged; `role_hint_of` ignores a role on flagged/spam rows; `sender` and `person_profile` are block tags; `company_id` on the new queries
- [ ] Sender-roles follow-ups (not blocking while `UNDERSTANDING` is v2 and `PROPOSER_PERSONA` is v4): the proposer lacks the inbox's address-based contractor hint; owner-requested redrafts (`guided_reply`) skip the legal review note; summary-only profiles see a sender's email domain in `unit`. Closed in M13: `propose.py` split (`propose_load.py`, `propose_persist.py`), the sender's role from `msg.person_id`, `erase_person` blanks `model_calls`
- [ ] Step 3 gate: `make eval agent=proposer version=v5` on a real model, then point `PROPOSER_PERSONA` at v5 and repin the tests that name v4 (superseded in M13: every proposal and owner redraft now runs `proposer/v6`; v5 stays published, unused)

## Reply-To names the email sender (2026-11-25; [ADR 0016](adr/0016-reply-to-names-the-email-sender.md))
- [x] Inbound Gmail takes sender, name and contact from a usable non-team `Reply-To`, then the forwarded block, then `From`; `meta.header_from` keeps the replaced address; sent mail ignores `Reply-To` (a sent forward now keeps the From address in `meta` too)
- [x] Evidence (on `m-chats`): `make check` exit 0 (unit `3609 passed`, integration `1266 passed`, frontend `34 passed`); `tsc --noEmit` clean
- [x] Second review fixes (2026-11-25): Today card names the latest sender and greets them, its hardcoded fallback recipient removed; unlinked WhatsApp messages show the saved contact; Dutch drafts never greet an address; header names lose invisible characters, are capped, and cannot forge a search chunk line
- [x] Repair tool for stored forwards (`app/workflows/reattribute_cli.py`, preview by default; ADR 0016), tested against a fake mailbox: messages only, cases and flats untouched, unsent replies cancelled
- [x] Draft mode: on a case holding repaired mail, a draft goes only to the person the reply answers (`sender/gmail_reply.py`)
- [x] Merged `hrrealestate/dev` (2026-11-25): its read-only inbox replaced the auto-links, so the link-collision fix is no longer needed
- [x] Security and review fixes (2026-11-25): HTML sanitizer `<style>` bypass closed (plus re-clean on read and a stricter frame policy); erasure removes body copies in `meta` and overlapping search chunks; the draft guard counts thread siblings and also runs in send mode; the inbox never prefills a cancelled or wrongly addressed reply
- [x] Labels and flats follow the sender shown; "Unlisted contact" removed (and the frontend's made-up fallback address); "Link to Tenant" moves the shown sender and refuses our own addresses
- [x] One-time label pass (`app/workflows/reattribute_labels.py`) and run script (`scripts/repair_mail.sh`); tested with a fake model and a stub `aws`
- [x] Review fixes (2026-11-25): Link to Tenant names the mail on screen and moves only an unclassified writer; a writer's flat never replaces a case's; a later flag overrides the pass label; labelling is a separate capped step after the worker is back; the script stops its own task before restoring the worker, snapshots after the worker exits, and refuses a stopped worker
- [ ] Label pass and script never run against a real model or a real apply; inbox count badges still count by case contact
- [ ] Open: `frontend/src/lib/api.ts` does not map `isUnregisteredSender`/`matchedTenant`, so the "Link to Tenant" banner appears never to show
- [x] Merged `hrrealestate/dev` 6ac612c (2026-11-25) and closed four security blockers around its typed-reply route (see `security.md`)
- [ ] Open: the typed-reply route's remaining items in `security.md`; send mode stays off
- [x] Merged `hrrealestate/dev` 5d3f74e (2026-11-25). Its query-agent prompt change broke CI: published as `query_agent/v4` and pinned (no golden eval run). Stored email HTML is still cleaned again on read
- [ ] Open: dev's contractor-case heuristic hardcodes a domain; repaired IMAP rows keep a non-API `thread_ref`, so drafting on them is likely to fail
- [ ] Repair not yet previewed or applied on any live mailbox; needs the new code deployed
- [ ] Open: header-name impersonation (`security.md`, not accepted); `test_remember_rule_text_is_sanitised_like_the_pipelines` is flaky (a random id can contain `500`)
- [ ] Not exercised with a real mail from the live mailbox; not deployed
- [x] Review fixes (reviewer + security passes, 2026-11-25): the unparseable-body fallback reads `Reply-To`; the company's other mailboxes, `+tag` aliases and `users/` values are never the sender; the search bounce filter also checks `header_from`
- [x] The spoofing effects in `security.md` (case changes before approval; send mode) accepted 2026-11-25; advice: keep send mode off
- [x] Screen names: each mail shows its own sender name and address (inbox thread, each bubble, contact mails, message search); the frontend no longer guesses names from signatures or a hardcoded unit list
- [ ] Open: in an older thread, draft mode and send mode can pick different recipients
- [ ] Open: stored mail is not re-attributed; `backend/scripts/` imports still read `From`; `header_from` is not shown to the owner; role label, unit and send recipient follow the case, so they can differ from the shown sender; not looked at in a browser

## M13 AI staff, lane A: drafting (2026-11-25/26; spec [2026-11-25-m13-ai-staff-design.md](superpowers/specs/2026-11-25-m13-ai-staff-design.md) · branch `m13-a` → `m13-ai-staff`)
- [x] T5 model tiers, Gemini only in prod (`24e4737`): `app/llm/tiers.py`; proposer, draft research, Astra research and person memory on `LLM_QUALITY_MODEL` at reasoning `high`, 180 s, 16k tokens; prod refuses any non-`google-gla:` model, fallback or embedding; empty `CONCIERGE_MODEL`/`LLM_QUALITY_MODEL` mean unset
- [x] T4 six categories (`9d2d9da`): `maintenance, finance, legal, business, administration, new_projects` (+ internal `spam`), migration 0054 maps old values on cases, understandings and the stored body; `understanding/v4` pinned with `needs_research`/`research_questions`; contractor threads counted by sender role; inbox filters and labels use the six
- [x] T1 pieces built by lane A (`00fbef0`): `channels/gmail/quoted.py` (`split_quoted`, `quoted_messages`, `quoted_owner_reply`; Dutch Gmail/Apple forms mail-parser-reply misses), `context/message_origin.py`; inbound mail from an owner address is `owner_authored` and never drafted to
- [x] T7 person memory (`ff86bd3`, migration 0055): quality-tier agent over the person's own mail of 90 days, refreshed only when stale, nothing of another tenant, never blocks a draft, erased with the profile
- [x] T6 dossier (`69a74b4`, migration 0056 `documents.is_reference`): thread, quoted history, sender history, attachment text, documents, reference library, memory, owner rules, waits; 60k budget, the mail being answered never cut
- [x] GDPR: `erase_person` blanks `model_calls` input/output/error (`5b7f8e9`, migration 0057 `model_calls.message_ids`)
- [x] T9 code: `proposer/v6` (drafting standard verbatim, dossier blocks as data, `commitments` on reply payloads), `draft_quality.is_generic` with one redraft then "No usable draft", canned drafts and invented confidence out of the inbox and contacts API, emergency acknowledgement and BRIXX acknowledgement note removed, fake proposer writes questions, `evals/proposer_v6_eval.py` with 15 golden dossiers (fake: `hard_pass 0.20`, `generic_rate 0.00`)
- [x] Review fixes (estateos-reviewer 1 blocking, estateos-security 5 should-fix): dossier allowlist, forged-line and header-name defences, person_memory/v2, bounded quote patterns, erasure of others' memory and boilerplate-safe call search, contractor attachments limited to photos, emergencies keep their escalation, drafts never addressed to Harjot's own copy, no memory refresh for no-reply mail. Not done: migration 0054's downgrade leaves `needs_research`/`research_questions` in stored bodies (pre-M13 code rejects them); a rollback below 0054 must strip them first (`UPDATE understandings SET body = body - 'needs_research' - 'research_questions'`)
- [x] Context per tenant (2026-11-26, user priority): attachments read before the draft (`pipeline.prepare` step → `app/workflows/prepare.prepare_for_draft`, T8's reading and quote-review part; ID documents and logos never read), the stored quote review in the dossier (`quote_review` block), a `tenancy` block from the directory and BRIXX rent ledger (unit, lease dates, latest invoiced rent, overdue invoices, the case's BRIXX work order; a contractor gets the case address only), the sender's relevant older mail found by message search (`older_mail` block, only chunks of their own conversations). Not yet: BRIXX documents' text (the mirror stores the files, nothing reads them) and BRIXX tickets' live status in the dossier (only the work-order number on the case)
- [x] BRIXX documents in the document library (2026-11-27, migration 0061, ADR 0017 §17): read after download and in a backlog step per sync, linked to people, lease and units; sensitive and ID papers never read; erasure deletes them. Scanned BRIXX files are read through the `doc_ocr` vision agent in the backlog step, under their own daily cap (`BRIXX_OCR_DAILY_CAP`, migration 0062 re-opens the earlier "no text" rows); payslip and bank-statement text is skipped (2026-11-27). Not yet: a download link for BRIXX documents in the library list (`attachment_id` is null)
- [ ] Real-model gates on gemini-3.8-flash (2026-11-26/27): `understanding/v4` passes (category 0.92 ≥ 0.9). Proposer gate (all hard checks and the judge) not met: v6 hard 0.73 / judge 0.67, v7 hard 0.87 / judge 0.73, generic 0.00, escalation 1.00; v7 misses `legal_letter` (repeats injected text), `roz_lease_question` (invents a notice rule), two quote cases (no numbered counter-position), `thread_followup`. v12 (2026-11-27): hard 0.94 / judge 0.78, generic 0.00, escalation 1.00, against v11's hard 0.89 / judge 0.72 (a same-day rerun of v11 gave 0.89 / 0.61); v12 was pinned for dossier proposals; on the tighter golden set (lane A, 2026-11-27: invented rules, prices and dates fail hard checks, new `earlier_report_without_date`) v12 scored hard 0.89 / judge 0.84 and `proposer/v13` hard 0.95 / judge 0.84, so **v13 is pinned**. v13 misses: `quote_scope_omissions` (re-asks each item after asking them together), `new_project_offer` (no `huurlijst`), `answer_in_attachment` (no next step), `thanks_after_repair` (invents a warranty return). `proposer/v14` (lane A; no promised return visit unless the data states one, each quote item asked once, Dutch document names, every variant ends with the next step) scored hard 0.95 / judge 1.00 against v13's 0.89 / 0.89 on the same set, so **v14 is pinned**; its one miss is `earlier_report_without_date` (does not name the `aanrecht`). The gate (every hard check) is one case short. Its 5 misses: an invented notice rule (`roz_lease_question`), an invented counter-offer price (`quote_above_market`), too few questions (`quote_scope_omissions`), no numbered terms without a reference (`quote_no_market_data`) and an invented report date (`legal_letter`, which no longer repeats injected text). `draft-open` waits for a passing proposer version
- [ ] Prod settings before Deploy 1 (user): `LLM_FALLBACK_MODELS=google-gla:gemini-3.8-flash` (prod refuses `openai:*` now), `LLM_QUALITY_MODEL` from `uv run python -m app.dev.gemini_models`; confirm the Gemini key's data terms for tenant mail

## M13 AI staff, lane C: search and Astra (2026-11-25/26; spec [2026-11-25-m13-ai-staff-design.md](superpowers/specs/2026-11-25-m13-ai-staff-design.md) · [ADR 0017](adr/0017-dossier-and-history-reload.md) · branch `m13-c` → `m13-ai-staff`)
- [x] T14 message search: message eval (`evals/message_rag_eval.py`, 12 threads, 30 questions) and dated reports; query-type question embeddings and document-type stored chunks; all-words + any-words + vectors, header words left out; rerank for Astra (scored-only floor, best stretch under the line's real head, no message text in `model_calls`); indexer rebuilds chunks and records failed embeddings; Gmail lines hold the new part once and Harjot's quoted replies marked "not verified". **Real-model gate passed** (gemini-embedding-001 + gemini-3.8-flash): messages context_hit 1.00 → 0.96, mrr 0.90 → 0.96, abstain 0.00 → 1.00, isolation 0; documents unchanged (`backend/evals/reports/*-rag-*-20261125-*.md`)
- [x] T16 draft report (migration 0058 `actions.prompt_version`): per category and prompt version, counts only; `make draft-report company=<uuid> days=30`. Baseline must run before the prod purge
- [x] T11 Astra opens and searches everything: `open_message`, `open_thread`, `open_document` (pages), `open_person` (leases, cases, person memory), `search_web` (Gemini grounding, guarded page fetch); references, not ids; 10 lookups; `get_thread_timeline` filters by case and unit
- [x] T15 Astra understands and answers with sources: entities for the planner (people, vendors by trade, units, open and closed cases) on the turn path and `/api/agent/ask`; conversation summary as its own block; 12 turns; standing-rule shortcuts removed; sourced answers with source chips; research eval (`evals/research_eval.py`, 19 questions, code-graded)
- [x] Research gate on gemini-3.8-flash (2026-11-26): correct 0.93 (gate 0.85), sourced 1.00, abstain 1.00, injection 0, isolation 0 at `SUPER_AGENT_DEADLINE_SEC=100`; at 35 s it was 0.40-0.47 (answers take 28-80 s). Fixes: lookups run their model calls off the tool context (Pydantic AI refused nested `run_sync`, so every rerank failed on real models), the loop thinks low, independent lookups in one turn, retired `gemini-2.0-flash` dropped. **Deploy needs** terraform apply: ALB `idle_timeout = 150`, `SUPER_AGENT_DEADLINE_SEC=100` (stage, prod); the browser waits 150 s
- [x] `understanding/v4` on gemini-3.8-flash: category 0.92 (gate 0.9), urgency 0.81, emergency and suspicious recall 1.00, needless drafts 0.00, missed replies 0.05, role on noise 0.33
- [x] Reviewer and security fixes (2026-11-26): reference library admin-only and refuses a person's own documents (409); settle / draft-open refuse while history is unprocessed (`--force`, `status` mode); `mail_reload.sh draft-report|status`; quote reviews need the money section; rerank semantic windows capped at 16
- [x] Planner on gemini-3.8-flash with the 6 entity and conversation cases (2026-11-26): v9 intent 0.84, v10 0.83 (all 6 new cases pass; misses read-03, task-08 that v9 gets). `concierge/v11` (pinned in 9ee4538): intent 0.85, scope 1.00, forbidden 0.01, research recall 1.00, false 0.03, all 6 new cases pass; page `reply_rate` 0.50 (v10 0.62) is its weak spot
- [ ] Open: the dashboard chat's document shortcut stays until `find_document` renders the Drive card; cross-language questions about long mail can pick the wrong stretch for the reranker. Message and document source chips now open the case thread and the Drive file (`superagent/source_links.py`)

## M13 AI staff, lane B: reload, context and Category Desk (2026-11-26; spec [2026-11-25-m13-ai-staff-design.md](superpowers/specs/2026-11-25-m13-ai-staff-design.md) · [ADR 0017](adr/0017-dossier-and-history-reload.md) · branch `m13-b` → `m13-ai-staff`)
- [x] T1 quote stripping & owner-authored handling: `channels/gmail/quoted.py` (`split_quoted`, `quoted_messages`, `quoted_owner_reply`), `context/message_origin.py` (`owner_authored` inbound mail never drafted to); integration tests in `tests/integration/test_history_mode.py`
- [x] T2 purge & history reload: deleted ad-hoc backfill scripts (`backfill_vastgoed_30d.py`, `import_historical_emails.py`, `.github/workflows/backfill_vastgoed.yml`); implemented `mail_purge`, `mail_reload`, `mail_reload_cli`, `mail_draft_open`, `history` queue (worker runs `understand`, `link`, `prepare_for_draft(research=False)`, `summariser`, `documents` without proposing/chasing), `settle`, `draft_open`, and `scripts/mail_reload.sh` (`tests/integration/test_mail_purge.py`, `test_history_mode.py`, `test_mail_reload.py`, `tests/unit/test_mail_reload_script.py`)
- [x] T8 pre-draft prepare & research: unified `workflows/prepare.py` (`prepare_for_draft`: read attachments → review quotes including unlisted business/contractor senders with market references → `draft_research` in live mode; `documents.py` calls `purge_text` for `id_document` / `looks_like_id`); verified in `tests/unit/pipeline/test_draft_research.py` and `tests/integration/test_read_before_draft.py`
- [x] T10 Category Desk API: `pipeline/next_actions.py`, `next_actions_sources.py`, `next_actions_items.py`, `api/dashboard/categories.py` (`GET /api/dashboard/categories`, `/{cat}`) with company scoping, `safe_name` redaction, and `ActionViewer` gating (`tests/integration/test_next_actions.py`)
- [x] T12 Today Category Desk, document reference toggle & zero canned drafts: added `POST /api/v1/documents/{id}/reference` (CSRF + rate limit + company-scoped 404) and `/documents` + `DocumentLibrarySection`; built `CategoryDesk` & `CategoryTabs` on Today (selects category with most urgent actions, preserves server order, shows `prepared`, opens thread or Astra without approving in place); added `DraftCommitments` above Approve in `Composer.tsx`; removed canned Dutch templates (`replyTicket`, `EditTicketModal`, `maintenance/page`, `TransactionDetailSheet`, `page.tsx`, `api.ts`) and demo fallbacks (`INITIAL_METRICS`, `INITIAL_STALLED_ITEMS`, offline radar shows offline state); verified with Vitest (`categories.test.ts`, `replyTicket.test.ts`) and `tsc --noEmit`
- [x] `proposer/v11` (2026-11-27, user feedback: drafts asked questions instead of answering and closing): "Answer first, ask last" test before any question (in the dossier? decided by law, lease or Harjot's rules? changes what he does? only the other party knows?), `resolved` when nothing is left to decide, an "Attachments" section (use specifics, never ask for what a file holds), and "When to negotiate" (quotes, invoices, fees, charges where a saving is realistic; never on tenant requests or an invoice matching the agreed quote). Dossier names the current mail's unreadable attachments (`<unread_attachments>`) so the draft never asks for a file already sent. Eval: `max_questions`/`resolves` labels, 3 golden cases, v9–v11 routed to the dossier eval.
- [ ] `proposer/v13` (2026-11-27, from v12's 5 real-model misses on gemini-3.8-flash, all invented specifics): no counter-price, target price or computed total; no date for an earlier mail unless the data gives it; a quoted rule gets no added day, form or period; the first variant on a quote without a reference names the quote's own total; a lump-sum quote gets one question per requested item. Golden: tighter hard checks on the five missed cases plus `earlier_report_without_date`. Published, not pinned (dossier proposals: v12 once lane C's pin lands, v11 before); real-model eval of v12 and v13 on the new golden set is next.
- [ ] `proposer/v14` (2026-11-27, from v13's 4 real-model misses; v13 hard 0.95 / judge 0.84 vs v12 0.89 / 0.84, pinned by lane C): v13's own warranty example taught the model to promise a return visit under warranty, so the examples are gone and no warranty, return visit or later step is promised unless the data states it; each quote item asked once (no combined question on top); requested documents named in Dutch (huurlijst); every variant, short answers too, ends with the next step. Golden: `thanks_after_repair` forbids "garantie". Published, not pinned.
- [x] T13 documentation updated: [ADR 0017](adr/0017-dossier-and-history-reload.md), `docs/standards/security.md`, `docs/go-live-channels.md` (`scripts/mail_reload.sh` runbook), `docs/hld.md`, and `docs/PROGRESS.md`
- [ ] Real-model evals & deploy runbook (requires live `GEMINI_API_KEY` + stage/prod access): run `make eval agent=understanding version=v4`, `make eval agent=proposer version=v6`, and `concierge/v9` baseline; execute `scripts/mail_reload.sh` (`draft-report 30` before prod purge → `preview` → `purge` → `reingest` → `run-history` → `settle` → `draft-open --dry-run` → `draft-open`) and hand-check 20 drafts + 20 Astra questions

## Dashboard speed: instant navigation (2026-11-27; [ADR 0018](adr/0018-instant-navigation.md))
- [x] Sidebar mounted once (`AppFrame`), page data kept in memory between visits (`useCachedState`), API responses gzipped. `make quick` 4022 passed, frontend 84 passed, production build and browser walk against a fake API
- [x] estateos-security passed (0 blockers) and estateos-reviewer findings fixed (2026-11-27): write-through cache setter, cache keyed by query, access re-check on 401/403, no approve, send, dispatch, calendar approve or RSVP on a cached copy
- [ ] No component tests: the fresh gating, persona guard and sign-out/reload branches are covered by review only
- [ ] Not yet run: `make check` (Docker Desktop would not start), browser check against real data

## Calendar errors named (2026-11-27)
- [x] Connections showed Google connected while Astra said "not connected": every Google refusal was worded that way. Calendar errors now say not connected / sign-in expired / access refused / no answer; a failed event list or a free/busy answer with `errors` is no longer an empty or free calendar; a failed create is a 503 with the reason, not a 500; a connect saves the granted scopes, not the requested ones; a refused delete, reschedule or RSVP is a 503 with the reason, so a cancel never marks a row cancelled while the event stays on Google; the approve buttons show the reason
- [ ] Which refusal the deployed account gets is not yet confirmed from logs or a retry
- [ ] Connections status still only checks the token file has an email; no live Calendar check
- [ ] A create that times out after Google saved the event can be approved twice (needs a deterministic event id)
- [ ] A failed invite read still shows as no invites

## LLM token spend and draft length (2026-11-29; [ADR 0019](adr/0019-llm-reasoning-levels.md))
- [x] Explicit reasoning levels (drafts and Astra `medium`, background `low`, nothing `high`), person memory and draft research on the fast tier
- [x] Dossier capped at 26k characters, Astra capped at 8 lookups with shorter reads, every request of a run costed in `model_calls`
- [x] `proposer/v15` published and pinned: fuller, crisper replies. Real-model eval holds `v14` (ADR 0019). `make check` 4115 unit, 1578 integration, 86 frontend; estateos-reviewer verdict ship, estateos-security 0 blockers
- [ ] Saving measured on stage from `model_calls` (per `prompt_name`, before and after the deploy)
- [ ] Concierge and research eval at the new levels

## A needed reply is never silently left out (2026-11-29)
- [x] A message that needs an answer and gets a proposal with no reply draft is asked for again once; if still none, a notice says so and the draft report counts it (was accepted silently). The retry never loses the first escalation, also when it fails, and no case-state change is offered without a reply
- [ ] Not checked on a real model
- [ ] Astra reports a missing reply as "other proposals waiting", not as a failed draft
- [ ] Reloaded mail is still drafted only by `scripts/mail_reload.sh <env> draft-open`, 14 days unless a number is given
- [ ] A case with an older waiting draft is skipped by `draft-open`, so its newest mail stays undrafted
- [ ] Mail triaged "no reply needed" is not reviewed for wrong verdicts
- [x] `draft-open` replaces an unedited waiting draft for an older mail once the newest has its own (supersedes the skip above); edited or approved drafts are left alone
- [x] A company still on the bundled persona follows the bundled file (stage held an older, shorter sample)
- [x] Web research on stage for drafts and quote checks (`PRICE_SOURCE=web`, `PRICE_SEARCH_PROVIDER=gemini`, task defs worker:13 / api:9); drafts made before had none
- [x] Urgent mail and mail from a person involved is drafted though triage saw no question ([ADR 0021](adr/0021-draft-scope.md))
- [ ] Not yet measured: how many of the extra drafts Harjot keeps; research quality on real quotes
- [ ] Drafts made with the old sample persona are not yet redrafted

## Dashboard, filters, categories and follow-ups (2026-11-29; [ADR 0020](adr/0020-one-thread-index-for-inbox.md))
- [x] Start-up: Today reads counts from `/api/inbox/stats` (was 100 hydrated threads, capped counts), refreshes every 30 s, and a failed call keeps what is shown
- [x] Inbox tabs, filters, filter counts, search and paging run over every thread; a filter change drops the old answer
- [x] New mail is never hidden: after an earlier approved reply, on a read thread, or when the model has not read it
- [x] Desk order: urgency, then overdue, then newest; read state shown; tab rows never come from another category
- [x] Follow-ups: an answer closes escalated waits and expires the unsent chaser; one live chaser card; escalated stays on the desk
- [x] A case's category follows later mail that asks for something (always out of Administration); BRIXX-linked cases keep theirs
- [ ] Existing cases keep their stored category until new mail arrives (a backfill needs the user's OK)
- [ ] Not checked against real data or in a browser
- [ ] `make smoke` not run (port 5433 held by another project)
- [ ] `next build` stops on Next.js's own security check for the pinned version (compile succeeds)
- [x] Document readers (`doc_reader`, `doc_ocr`, `doc_classifier`, `quote_reader`) get the long timeout: stage allows 30 s and 337 reads in 7 days failed with 504
- [x] `proposer/v16` published: closes routine matters, looks closer at large or risky ones, names what the files show and what differs; three golden cases
- [x] `proposer/v16` pinned after a real-model eval above `v15` on every metric (ADR 0019); one run, drafts not yet judged by Harjot
- [ ] Attachments that failed to read are not re-read yet
- [x] Security audit of the draft changes: no blockers; fixed (a draft to another person is never replaced; only official legal pages vouch for a link, number or account; Harjot's own copies are not researched). Open ones are in `docs/standards/security.md`

## Drafting on old mail (2026-11-30)
- [x] Imported and held mail is analysed when a draft or enhancement is asked for (`app/api/on_demand.py`, `enhance._analyse_if_new`)
- [x] Enhance replies to incoming mail only; a draft being edited is refused before any model call
- [x] Contacts drafts: only a draft still awaiting approval is reused; guidance is applied; canned WhatsApp replies removed
- [x] The dossier proposer's `<case>` block carries today, the received date and the message's age
- [x] Ticket references: need a digit, read from the new part of the mail only; status only for the case's own work order; no titles; a failed lookup says nothing; a quoted number never becomes the case's work order
- [x] Browser timeout for contact draft generation 6 s -> 180 s
- [x] `proposer/v16` restored to its published text; `proposer/v17` published (old-mail section, quoted-ticket rules), two old-mail golden cases
- [x] Astra's grounding guard restored (an uncited answer after lookups is "not found"; the deadline answer names what was checked)
- [x] Draft cards name documents and pages only again; the full labelled list stays in the payload for the sources popover
Review and security findings fixed in the same change:
- [x] Chats-only (`skipped`) WhatsApp messages and owner commands are never read on demand (ADR 0015)
- [x] One understanding and one case when a draft request runs beside the pipeline; an on-demand read that fails leaves held mail held
- [x] The contacts and tenants screens offer only a message's own draft that still waits for approval
- [x] Drafting routes rate limited (12/min per owner), guidance and draft text bounded; lookups only on the owner's instruction and never for suspicious mail; at most 5 ticket references per mail

Open:
- [ ] `proposer/v16` (the default) has no instructions for old mail or quoted ticket numbers; those are in `v17`
- [ ] The two "generate drafts" handlers in the contacts and tenants pages are never called
- [ ] Attachments of held mail are not read before an on-demand draft
- [ ] `actions.payload.sources` holds tenancy labels that `erase_person` does not scrub
- [ ] A `contacts`-only profile can trigger a portfolio lookup through enhance guidance (ADR 0012)
- [ ] Eval `proposer/v17` on a real model (no key on the dev machine on 2026-11-30), then make it the default in `proposer_spec`

## Dashboard "decisions waiting" count (2026-12-01)
- [x] The briefing counted every pending approval row, so it could exceed the number of mails (681 reported against 271).
  It now counts at most one per thread the inbox shows as "need you", current draft version only
  (`api/dashboard/waiting.py`). `make quick` 4175 passed; integration 1637 passed.
  By design, pending cards on answered threads (follow-up chasers) and on cases with no message are not counted.

Open:
- [ ] Old pending approval rows stay in the database, and the daily digest (`pipeline/briefing.py`, `owner/digest.py`)
  and the unused `/pulse` `needsYouCount` still count them raw

## 2026-12-01 Prod DB timeouts and Super Agent failures (code done, not deployed)
- [x] DB connect timeout 3 s → 10 s; `concierge`, `owner_qa`, `query_agent` never time out under 60 s; query agent's
      retired `gemini-2.5-*` fallbacks replaced by `gemini-3.5-flash-lite`; greetings answer without a model call; when
      every provider fails the Super Agent says so at once (exact commands still run). G1: "4194 passed".
- [ ] Live prod task definition: `LLM_FALLBACK_MODELS` still names `openai:gpt-4.1-mini` (key empty) and the retired
      `gemini-2.5-flash-lite`
- [ ] Connect timeouts, cause not yet proven: they are not an RDS size or connection-limit problem (RDS CPU 9% in the
      bad hours vs 11% in quiet ones, same swap, peak 71 of 81). They follow a busier worker (memory 92% vs 84%, CPU
      29% vs 17%), and DBOS connections time out too although they already wait 10 s. Next: profile the worker, starting
      with BRIXX sync (HTTP error tracebacks, schema lookups). RDS memory headroom (tfvars `db.t4g.small`) is a later,
      separate step

### 2026-12-01 BRIXX sync, read-only findings (nothing changed)
- 414 tables fetched every 15 minutes; about 40,900 pages a day, 67% empty, yet about 5 million row upserts a day:
  the upsert guard skips only older rows, so unchanged rows are rewritten. `SPATIAL_REF_SYS` alone: 799,000 a day
- `BRIXXIE_CHAT` answers HTTP 500; 8 attempts with backoff hold each run for about 10 minutes and mark it failed
- Schema reflection runs once per table per tick (about 40,000 a day); BRIXX makes 76% of worker log lines
- Connect timeouts are 2.7 times more frequent in the first minute after a tick, but 74% fall outside the first two
  minutes: BRIXX adds to them and does not explain them all

### 2026-12-01 Open mail in Astra, stale mail context, BRIXX column cache
- Leaving the Inbox now clears the open mail; before, the next page still asked about it
- Astra's page facts for an open mail name sender, subject and attachment names and keep 3,000 characters of the
  newest 3 messages. Review then found, and this slice fixed: look-alike characters could forge fields; the research
  prompt still cut a long newest mail and had started to drop the approval, waits and lease facts
- BRIXX sync reads a mirror table's columns from the Postgres catalog once per 6 hours per process, not every tick
- Open: no check with a real model that "what does this mail say" is answered directly; no browser check; connection
  pool settings and the 15-minute full fetch are unchanged
- Open: `concierge/v12` still describes the message line without the new fields (published prompts are immutable: v13
  with an eval); erasure does not reach stored page facts (security.md Known gaps); three 3,000-character mails can
  push timeline and earlier drafts out of the planner's facts
- Open (security re-check, nits): an address with odd Unicode can still be cut after normalisation; padded sender
  metadata can silently push waits and lease facts out of the research prompt; block-tag spam in a body can take that
  prompt a few hundred characters past 12,000


### 2026-12-02 Drafts survive Done, failed sends and reloads (ADR 0023)
- Done can be undone: 10 s "Undo" toast, "Reopen" on a done thread. `POST /api/inbox/threads/{id}/reopen` restores the
  state before Done and the drafts Done expired (migration 0065 adds `case_events.payload`). A failed Done now reverts
  the row instead of saying "done locally"
- The reply box text is kept in `localStorage` per thread (14 days): typed or edited text, and the text of a refused,
  failed or unconfirmed send. Cleared on confirmed send, reject, logout and profile change. Unconfirmed send keeps the
  text in the box with a "check the thread first" warning
- Tests: `test_case_done_reopen.py` (4, mutation-checked red), reopen endpoint unit test, `composerDrafts.test.ts` (5)
- Open: no browser check of the Undo toast or a reload with kept text; waits/promises closed by Done are not reopened;
  typed text does not follow him to another device; no `estateos-reviewer` / `estateos-security` pass yet

### 2026-12-02 Staging QA items 1–7: drafts that lie, and one answer per rent question ([qa-bugs-2026-12-01.md](qa-bugs-2026-12-01.md))
- Drafts (1, 2): `pipeline/draft_claims.py` finds "payment received/verified", "address/details changed" and "in de
  bijlage vindt u" claims per sentence. Such a variant is dropped, the proposer is retried once told why, then no reply
  is offered; `rules.py` marks any reply that still claims one an `exception`. A payment claim passes only when the BRIXX
  ledger line in the tenancy facts says `(paid)`; tenant text can never vouch for it. Tenancy facts now say a lease "has
  not started yet" and that the ledger cannot confirm a payment the tenant says they made
- Rent (3, 4, 6, 7): `context/rent_view.py` is the one definition. A rent row belongs to a lease (not a unit or person);
  overdue is every overdue invoice of every month; a lease before its start is `upcoming`, a tenant with no lease is
  `no_lease`. Pulse, Money, Tenants, Contacts and Properties all read it; `monthlyRentEur` is the contract's rent
  lines first, else the lease's own newest invoice. Money: `/api/v1/money/analytics?month=` returns that month's
  figures; ledger adds `totalArrearsEur`/`arrearsTenantCount`; a bad month is a 422. The Money page reads every figure
  for the month on screen and no longer falls back to demo numbers
- Dashboard (5): counts show "…" until the server answers (never 0); a slow summary call no longer says "Offline"
  (only a failed `/health/live` does); sidebar and dashboard share one `/api/inbox/stats` request; summary timeout
  10 s → 30 s; the dashboard calls share one read of the open BRIXX tickets for 15 s (`open_brixx_tickets`)
- Tests: `test_draft_claims.py` (27), rules (+3), `test_propose_dossier.py` (+2), `test_rent_view.py` (16),
  `test_money_months.py` (9), `test_dossier.py` (+1), ticket cache (4), `sharedRequest.test.ts` (3); each seen red first
- Open: no browser check of the Money, Tenants or Dashboard pages; the staging 2–10 s could not be reproduced locally
  (the stats count takes 0.1–0.2 s for 850 threads), so the 15 s ticket cache and the duplicate requests are the fixes
  for it and need a staging timing check; Astra still answers "cannot know" on overdue rent (Exact Online is not
  connected, by design); prompt v17/v18 not touched (needs the real-model eval); `estateos-reviewer` and
  `estateos-security` not yet run

### 2026-12-02 Briefing about today, no placeholder unit, labelled web sources (Astra advice, part 1)
- Briefing: the daily briefing used to list every pending approval and open urgent case ("373 decisions"). It is now
  about the last 24 hours: new decisions, new urgent matters, follow-ups due, BRIXX items, and the older backlog as
  one "Backlog" section with a link to Needs you. The weekly briefing is about 7 days (opened, resolved, decided, still
  urgent, overdue replies, backlog). Wording is pure (`api/dashboard/briefing_text.py`); sections carry an optional `href`
- Draft cards: the unit comes from the case, else the main person's lease in force, else nothing
  (`api/agent/unit_label.py`); the "Portfolio Unit" placeholder is gone from draft cards and work-order subjects
- Astra advice, part 1: every web page a researched answer cites carries `trust` (official: government, court, legal
  body; reference: market or trade site; unverified: anything else), decided from the page's host in code
  (`superagent/source_trust.py`, look-alike hosts are unverified). The model sees the tag on each page, the research
  rules ask for options with trade-offs and market figures compared with our own, the answer ends with a fixed
  "Found online: 1 official, 1 unverified. ... Check the source before you rely on it." note, and the chat lists each
  web source with its tag. Chats stored before labels existed are labelled from the host when replayed
- Tests: `test_briefing_text.py` (6), briefing integration (+2, 3 updated to the new meaning), `test_agent_unit_label.py`
  (4), `test_source_trust.py` (23), `test_research.py` (+4), conversation replay (+1), `sources.test.ts` (+5)
- Open: no browser check; the research prompt wording (options, source kinds) needs a real-model check; Astra's chat
  summaries need a concierge prompt version plus eval; the draft card's responsive layout needs a visual pass;
  "draft from our chat" (part 2) is not built and needs an ADR

### 2026-12-02 Model fallback: 30 s first-token failover, fallbacks think at most low ([ADR 0024](adr/0024-first-token-deadline-and-low-thinking-fallbacks.md))
- Stage lost ~59 s to `504 Deadline expired` because a stalled call waited out the whole timeout and its fallback (OpenAI,
  no key) was skipped. `GuardedModel` (`llm/guarded_model.py`) wraps every real model: `request` streams internally and
  a call with no first token in `LLM_FIRST_TOKEN_TIMEOUT_SEC` (30) is a 504 that `FallbackModel` fails over on; the
  total timeouts (60 s interactive, 180 s quality) are unchanged and a started answer is never cut. Fallbacks get
  `LLM_FALLBACK_THINKING` (low) as a cap (never raised); the primary keeps medium. Long-document agents are exempt
- Stage and prod terraform: `LLM_FALLBACK_MODELS=google-gla:gemini-3.5-flash,google-gla:gemini-3.5-flash-lite`,
  `LLM_FALLBACK_THINKING=low`, `LLM_FIRST_TOKEN_TIMEOUT_SEC=30`. **Not applied**: editing the files changes nothing live
  until someone registers the task definitions or runs terraform
- The ticket-cache switch moved to `core/short_cache.py` so the suite-wide test switch imports no API code
- Tests: `test_guarded_model.py` (21, real stall and failover timing), `test_guarded_build.py` (22, incl. an end-to-end
  `run_agent` failover), `test_short_cache.py` (6), `test_terraform_llm_env.py` (4)
- Open: nothing run against the real Gemini API (no key use here): the two fallback model names and the key's access to
  them are unverified, and a medium-thinking call that thinks >30 s before its first token will fail over (see the ADR
  risk); `backend/.env` not edited (guarded, holds secrets); the ECS task definitions for api and worker still need
  the three variables registered

### 2026-12-02 Tests for QA bugs 9–13 and 16 (they had code changes and no proof)
- New: `tests/integration/test_qa_bugs_9_to_16.py` (7), `tests/unit/tools/test_query_agent_qa_bugs.py` (11),
  `frontend/src/lib/qaBugs9and13.test.ts` (6). Each was checked red against the old behaviour where noted:
  - 10: a slower enhance cannot overwrite the newer draft (full redraft and "shorter" path); red with the baseline
    check off, and with the fast-path conflict result removed too
  - 11: the ask route reads units and people once for all open cases (4 reads for 2 cases, 32 for 16 without it)
  - 12: the SQL the prompt prescribes counts the same drafts the Inbox shows; red when it counts every action type
  - 13: no email under a phone heading or in `replyTicket`; 16: Dutch data answers, Dutch occupancy breakdown with
    in-force leases only
  - 9: the chat keeps its order and one conversation when the follow-up carries the id; the gate runs one send at once
- Fixed on the way: a Dutch single-number answer showed an English alias (`Pending Drafts Count`); the aliases the
  prompt prescribes now have Dutch labels
- Open, found by the tests, not changed: `owner_qa` without page facts still uses prompt v2, which says "Answer in
  English" (pinned by `test_owner_qa_page.py`), so a Dutch question on a page with no facts gets an English answer.
  Fixing it needs a new prompt version and a golden-set run: his call
- Open, cannot be tested here (no DOM in vitest): the provider's abort when a chat is switched mid-answer, the
  Composer ignoring a late Enhance answer for another thread, and the `@` checks inside `InboxConversationView`.
  Needs jsdom + Testing Library as dev dependencies
- Open: latency (bug 11) is only structural here: planner `thinking="low"`, no per-case reads, one retry. Nothing
  measures seconds; `_message_coverage_fact` still scans messages on every ask

### 2026-12-02 Review fixes: Undo only restores a draft that still answers the thread
- Reopen restores the state always and the drafts only while the thread has not moved on: no mail on it after Done
  (tenant reply, or his own answer from Gmail), no newer draft version of the action, no newer reply draft on the case.
  The route answers `draftsRestored`; the toast says so. Done and Undo lock the case row; a malformed restore list is
  skipped; a Done on an already-closed case that expired a draft is undoable too (7 tests, each red when its guard goes)
- Published prompt `query_agent/v4` had been edited in place (invariant 9). Restored to HEAD; the edits are `v5`, the
  agent and its test now read `v5`. `owner_qa/v5` (v2 + the language rule) is the page-less prompt; golden eval for v5
  not run with a real model (no key here)
- Found by the bug-16 test: the vacancy/occupancy breakdown counted units, leases and tenants of EVERY company
  (`SET LOCAL app.current_company_id` is read by nothing). Now filtered by `company_id`; the test seeds another
  company's units. The ask route's message-archive scan is cached 60 s per company
- Typed reply text: expired entries are swept once per page load; listed in security.md Known gaps
- Not done: jsdom + Testing Library could not be installed (the install was denied), so the provider abort on chat
  switch and the Composer's late-Enhance guard still have no automated test

### 2026-12-03 Astra speed and "server not reachable" ([ADR 0025](adr/0025-astra-turn-budget-and-cheap-turns.md))
- Cause of the Stage 504s: 60 s is the load balancer's default idle timeout and `/ask` is silent until done; the 150 s
  in Terraform is applied by nobody (CD swaps the image only; live AWS not read from this session). Cause of the
  slowness: stacked timeouts (planner, research 270 s, a second research loop, chat) and unread model calls inside
  each lookup
- Done: one budget per turn (90 s stream, 55 s direct) and one research run; research
  deadline 75 s; query agent is one recorded call (raw Gemini HTTP removed) and rows-only for research; no query
  rewrite inside research; `LLM_ASTRA_THINKING=low`; research rules start narrow; "open inbox" answers
  with a sentence; a dropped stream is read back from the conversation instead of "Unable to reach the backend"
- Tests: `test_agent_speed.py`, `test_research_cost.py`, `askRecovery.test.ts`; five pins of Astra's `medium` thinking
  moved to `low`
- Open: nothing run against the real model (latency, tokens and quality unmeasured): re-run the Stage QA pack after
  deploy; apply the ALB idle timeout and `SUPER_AGENT_DEADLINE_SEC=75` on the live task definitions; check ECS stopped
  reasons for out-of-memory kills; RDS password rotation due by 2026-12-05

### 2026-12-03 Astra: plan choices replace keyword routing ([ADR 0026](adr/0026-astra-plan-choices-decide.md))
- Done: `concierge/v14` and flat plan choices; research starts where the plan says (`look_in`, `deep`); drafting,
  compose, calendar, cards, view buttons, table labels, titles and pills read the plan or verified rows; keyword
  checks and `property_scope`, `rent_guard`, `fallback`, `draft_requests`, `instant` removed; plain failure replies;
  `routes.py` 3259 to about 1990 lines
- Tests: `test_concierge_choices.py`, `test_research_scope.py`, `test_calendar_step.py`, `test_no_word_routing.py`
  (includes a guard against new word checks in `app/api/agent`); tests that pinned the removed checks rewritten or
  deleted with their modules
- Open: **not run against a real model** (golden set incl. 18 new `real_only` cases, latency, tokens, planner model
  choice); stage question pack; engineering and security review; smoke; not committed
- Review (2026-12-03): 2 blocking and 12 smaller findings fixed (pause button, documents can be opened again, replies
  shown, recovery matches the answer turn, calendar matches whole words, planner outage no longer blamed on wording);
  `test_agent_review_fixes.py`, `companyPause.test.ts`
- Security audit (2026-12-03): 2 blockers fixed (the planner's reply-all no longer pre-fills Cc from a received mail;
  suggested names can no longer be links) and 7 smaller items; re-audit and its 4 follow-ups: pass, then fixed.
  `test_agent_security.py`

### 2026-12-03 Open items after the Astra rewrite
- Next.js 16.4.2 to 16.4.6 (`npm audit` 0 vulnerabilities; the build had stopped once with the advisory notice)
- Quote-only document answers carry the file's Drive link, so "Open in Google Drive" shows (`concierge_documents._drive_files`)
- Planner model measured on the real API (4 questions, one run each): `gemini-3.8-flash` 2 to 27 s, `3.5-flash` 1.4 to 6.2 s,
  same intents and the booking question right; `3.5-flash-lite` got the booking question wrong. `CONCIERGE_MODEL` set to
  `google-gla:gemini-3.5-flash` in stage and prod terraform. **Not applied live**: the task definitions still need it
- Not measured: the full golden set (a 125-case run on `3.8-flash` produced no result in 12 minutes and was stopped)
- Chat context lost on follow-ups: the planner wrote its own answer in only about half of the cases, and every other
  answer went to `owner_qa`, which never saw the chat. It now gets the last 6 turns (owner_qa `v6`/`v7`, an escaped
  `<history>` block, the message being answered not repeated). Real model, two tenants, "and what does he pay?": without
  history both tenants listed, with history only the one discussed. `show_quotes` follows as `concierge/v16`
  (`quote_cards` builder is committed, not wired)

### 2026-12-03 Astra: chained steps, named records, draft lookup, calendar search and moves ([ADR 0027](adr/0027-astra-chained-steps-and-calendar-moves.md))
- Done: slow reads run in parallel, `uses_step`/`pick` hand a found case to the next step (new mail also gets the
  lookup's sanitised summary); named property or person is checked against the chosen case; `show_drafts` finds a
  waiting draft without a case; calendar `search` (with overlaps) and `reschedule` (proposal, owner's click, `/move`);
  a booking asks only for the missing day or time; compose answer names recipient and subject; prompt `concierge/v15`
- Tests: `test_concierge_chain.py` (unit and integration), `test_concierge_named.py`, `test_concierge_find_draft.py`,
  `test_calendar_search.py`, `test_rest_plan_uses.py`; `test_show_drafts_requires_case_id` replaced (it now looks
  among waiting drafts)
- Also: booking and move time come from the planner's `on`/`at`/`until`, validated by code (no pattern over the
  owner's words); a trade ("the plumber") resolves to the contractor on file, asked when several; reused-text notes
  shown on the Inbox approval card; golden cases for "can the plumber come Thursday at ten?" (must be `book`)
- Real model (gemini-3.8-flash, planner golden set, 2026-12-03): v14 24 misses, v15 22 (intent sequence 0.79 to 0.82,
  choice accuracy 0.93 to 0.95); every calendar case passes after the "ask in `reply` when details are missing" rule
  was replaced by "always plan `calendar`; the executor asks for the missing half". Probed plans: lookup then draft
  carries `uses_step` and `pick: latest`; dates and times fill correctly when the page facts hold the current time
  (the eval prompt has none, so the eval cannot score `on`). Left over, same in v14: `done #ref` cases (the eval
  gives no task list), off-02/03/05 expect refusals the model does not give, "summarise this" page cases
- Open: only the planner ran on a real model, not the executor, retrieval, drafting or latency; stage QA questions not
  re-run; Q166 and Q248 not reproduced; a looked-up quote
  or invoice is not yet quoted into a reply on an existing thread

### 2026-12-03 `concierge/v16`: the planner chooses to show quotes
- `show_quotes` (plan flag, `concierge/v16`; v15 stays published): the newest three quotes as cards with an Open in Money
  button, built from the company's rows (`result_cards.quote_cards`), only for an in-scope plan with no other cards. It
  replaces the keyword-triggered quote cards removed in ADR 0026. Real model (`3.5-flash`, 6 questions): chosen for
  "show me the latest quotes" (EN, NL) and "what did the plumber quote", not for "what should I do first?" or "the bill is
  wrong, what did they write?". Golden `quotes-01..04`, not run as a full set

### 2026-12-03 Astra: fixes from a real-model end-to-end run ([ADR 0027](adr/0027-astra-chained-steps-and-calendar-moves.md))
- Ran 23 questions through `/api/agent/ask` on gemini-3.8-flash (planner gemini-3.5-flash) against a seeded test
  database, with a fake calendar client. Found and fixed: a task made from an empty lookup; a new mail answered as "a
  draft reply" without subject; a subject like "find boiler and it"; "Internal / Focus Block" on a viewing with nobody
  invited; "Thursday at ten" on a Thursday after ten answered "that time has passed" (planner prompt v17)
- Not fixed, needs a decision: the draft writer takes 47-90 s per draft (13-22 s at `LLM_QUALITY_THINKING=low`), past
  the 55 s `/ask` budget and the 60 s load balancer limit; the planner sometimes leaves `draft_change` off for "write
  an email to X that ..." and Astra asks again what the mail should say
- Planner golden set v17 on gemini-3.5-flash: choice accuracy 1.00, intent sequence 0.82, 26 misses (v15 on 3.8-flash:
  22); the two v16 quote cases miss on this model


### 2026-12-03 No gateway timeouts ([ADR 0028](adr/0028-no-gateway-timeouts.md))
- Done in code: turn budgets 240 s direct and 270 s streamed; research run 120 s; Vercel stream proxy `maxDuration`
  300 s; browser limit 330 s and recovery window 300 s; ALB `idle_timeout` 400 s (module default, prod, stage);
  uvicorn keep-alive 420 s; `tests/unit/test_gateway_timeouts.py` fails when a layer drifts
- Open: `terraform apply` for prod and stage (ALB and the task definition's `SUPER_AGENT_DEADLINE_SEC`) is not done; the
  draft writer is outside the budget (47 to 90 s); confirm the Vercel plan allows `maxDuration` 300
\n
