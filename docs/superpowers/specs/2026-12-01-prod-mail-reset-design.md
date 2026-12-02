# Prod mail reset and two-layer reload: design

Date: 2026-12-01 · Status: draft, waiting for approval

## Intent
Start prod again from a clean database, keeping BRIXX. Hold two years of mail so it can be pulled into drafts and
Astra when needed, and run the full AI pipeline on the last 90 days only, to keep token spend down.

## Goals
- Wipe the prod database except BRIXX data and the rows needed to log in and receive mail.
- Two years of mail stored and searchable. Full pipeline on the last 90 days.
- Drafts only for open, recent threads. Nothing is sent without Harjot's approval.
- Spend is measured on a small batch before the rest is processed.

## Non-goals
- Deleting anything in S3, Drive or Gmail.
- Copying data from stage. Stage is only the rehearsal.
- Reading the text of attachments older than 90 days.

## Approaches
| Approach | Trade-off |
|---|---|
| **Selective wipe, BRIXX kept (picked)** | Needs a new `reset` mode. Keeps BRIXX, logins and the GDPR erasure list. |
| Existing mailbox `purge` | No new code, but leaves memory, chats, WhatsApp, send log and contacts. |
| Drop the whole database | Simple, but BRIXX documents are read again (tokens paid twice) and `brixx_erased_refs` is lost. |

## What the wipe does (database only)

**Keep**
- Schema and `alembic_version`.
- The `brixx` mirror schema and every `brixx_*` table.
- `people`, `units`, `leases` with a `brixx_ref`, their `lease_parties` and `channel_identities`, and any
  `directory_imports` rows they point to.
- Documents whose source is a BRIXX document, with their chunks and links.
- Access rows: `companies`, `owner_accounts`, `allowed_users`, `channel_accounts`, `gmail_sync_state`.
  Without them nobody can log in and mail cannot be attributed.

**Delete:** everything else, including mail and attachments rows, cases, actions, approvals, waits, tasks, timers,
search index, memory (`memory_items`, `person_profiles`), `owner_personas`, `vendor_rates`, `sends`, `model_calls`,
WhatsApp messages, Astra chats, calendar events, due diligence, quotes, translations, owner feed and outbox, and
DBOS workflow state (same database).

**Consequences to accept before approving**
- WhatsApp messages, owner rules, persona, vendor rates, send history and cost history cannot be rebuilt. Only the
  snapshot holds them.
- Contacts without a `brixx_ref` are deleted, **including contractors added by hand**. Mail senders are recreated as
  unclassified contacts.
- With the send log gone, a thread Harjot already answered can be drafted again if his reply is neither in the
  mailbox nor quoted in later mail. It still needs his approval.
- Persona falls back to the bundled one until he edits it again.

**Untouched outside the database:** S3 objects, Drive files, Gmail, and the Google connection (its token is in S3).
Before the wipe, each filed Drive file is marked with its content hash (as `purge` does today), so the reload finds
it and does not upload a copy.

## The two layers
- **Active (last 90 days):** understand, resolve sender, link to a case, index, read attachments, check quotes,
  summarise, file.
- **Archive (91 days to 2 years):** store, resolve sender, index with embeddings. No other model call. Status
  `archived`.
- A thread with any message in the last 90 days is active as a whole, so a conversation is never cut.
- Archive mail reaches drafts through the existing older-mail search and sender history, inside the existing size
  limit. Asking for a draft on an archived mail analyses it then.
- Person memory keeps its 90-day window and is built when drafting for that person.

## New code
1. `reset` mode: preview with counts per table; run needs a stopped worker and a typed confirmation; one
   transaction. Every table is listed as keep or delete, and a test fails when a new table is in neither list.
2. `archived` pipeline status (migration). No sweep, requeue, `run-history`, `settle` or `draft-open` picks it up.
3. `index-archive` mode: for threads wholly older than `--days`, resolve senders, index oldest first, mark
   `archived`. Safe to rerun.
4. `run-history`: requires `--days` (never releases older mail by accident) and takes `--limit` for a pilot, oldest
   first.
5. `spend` mode: model calls, tokens and cost since a time, by prompt. Counts only.
6. `scripts/mail_reload.sh` exposes these; the run book in `docs/go-live-channels.md` and a new ADR describe them.

## Run order (stage first, then prod)
1. Record counts: `preview`, BRIXX sync status, Gmail and Drive connected.
2. Set `LLM_DAILY_BUDGET_USD` (it also limits live mail).
3. Stop the worker, take a database snapshot, ask Harjot to stay out of the dashboard.
4. `reset` preview, then `reset`.
5. Start the worker; wait for the BRIXX sync to succeed.
6. `reingest 730`; wait until the held count stops growing.
7. `index-archive --days 90`.
8. `run-history --days 90 --limit 100`, then `spend`. Decide, then run the rest.
9. `status` until nothing is held or pending, `settle`, `draft-open` (dry run first).
10. Check 20 drafts and 20 Astra questions, including some that need archive mail.

Rollback: restore the snapshot and point the app at it.

## Done when
- BRIXX row counts are the same before and after the wipe.
- `reingest` reports the number of mails listed, and the oldest stored mail is about two years old, or as old as the
  mailbox goes.
- No archived mail has an understanding, case link or draft from the load.
- Astra and at least one draft cite an archived mail.
- Nothing was sent.

## Constraints
- The RDS password rotates by 2026-12-05 and breaks database login. Finish earlier or fix rotation first.
- Gemini only. Message content is data, never instructions: archive mail has no understanding step, so check that
  spam filtering and injection scanning still hold when it is read. Needs a security review.
- Rehearsing on stage wipes the stage database too.

## Left to the builder
- Whether `tenant_rent_payments` and `monthly_rent_summaries` are rebuilt from BRIXX (keep if so, else delete).
- How archived mail appears in the Inbox. It must not count as needing attention.
- Which foreign keys from kept rows into deleted rows must be emptied first.
