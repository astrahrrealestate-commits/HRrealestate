# Gmail metadata, mail-chain context for Astra, and fuller send (reply-all, Cc/Bcc suggestions, forward)

Date: 2026-12-02. Status: draft for approval. Amends [ADR 0022](../../adr/0022-owner-chosen-email-recipients.md) (new ADR 0023).

## Intent and why
Harjot said: EstateOS must handle the major Gmail send-side things (Cc, Bcc, reply, reply-all, forward, sent mail) and must
store **all metadata of received mail**, because Astra and the other agents decide better when they know who is in the
loop (notary, VvE, colleague), who merely forwarded a mail, and whether a mail is automated or suspicious.

Today: `to` and `cc` are stored in `MessageRow.meta`; Bcc is not; for a forward only the original sender is kept;
Astra's `<page_facts>` message line carries from/subject/files only; the owner can type To/Cc/Bcc in the send dialog
(ADR 0022) but nothing suggests them, there is no reply-all and no forward.

## Goals
1. Store a whitelist of envelope and forward metadata for every Gmail message (no DB migration; `MessageRow.meta`).
2. Give Astra and the Understand/Proposer context who is on each message and who forwarded it.
3. Make replying smarter: reply-all Cc suggestions and a forwarder-vs-original-sender To choice, both visible in
   `SendConfirmModal` and confirmed by his click.
4. Forward a mail (with attachments) to a saved contact, from Astra or from a button, as a normal approval card.

## Non-goals
- Mailbox actions (archive, star, label, mark read, trash). Gmail port stays read-only. Separate decision later.
- A recipients table or any migration. WhatsApp. Auto-send of anything. Bcc on received mail (Gmail never shows it).
- Changing `_real_sender` routing, thread/contact linking or case linking.

## Anti-goals (a failure even if it "works")
- Any address reaching a send that Harjot did not see in the dialog and confirm by his click.
- An address, message id or recipient taken from model output without a DB check (invariant 6, ADR 0022).
- Existing mail linking differently after the change.

## Constraints
Invariants 4 (tenant scoping), 5 (send isolation), 6 (content is data), 8 (contracts), 9 (published prompts immutable),
`extra="forbid"` on model schemas. `meta` is JSONB, so new keys need no migration. Header text is hostile input:
every value goes through `clean_header`, is single-line, capped, and sits inside existing `<page_facts>` delimiters.

## Approaches considered
1. **Metadata in `meta`, server-derived send help (chosen by Harjot).** No migration; suggestions come from stored
   headers, never from the model; sender unchanged except forward. Trade-off: "all mail cc'd to X" is a JSONB scan.
2. Separate `message_recipients` table: typed and fast to query, but a migration, backfill and repository code with no
   query that needs it yet.
3. Metadata only, send later: leaves Cc/Bcc/forward unfinished.

Delivered as three slices, each shippable alone.

## Slice A: ingest and backfill
**Parse** (`channels/gmail/mime.py`, `parsed.py`, `forward.py`) and **store** (`inbound.py`) these `meta` keys, omitted
when empty (existing rule):
- `bcc` (list; present on mail we sent, when Gmail's raw format includes it), `bcc_to_us` (inbound only: our mailbox,
  compared untagged, is in neither To nor Cc), `sent_date` (Date header, ISO UTC), `reply_to` (all addresses),
  `delivered_to`, `list_id`, `list_unsubscribe` (first https/mailto target), `auto_submitted`, `importance`,
  `auth` = `{spf, dkim, dmarc}` each `pass|fail|none` parsed from `Authentication-Results`.
- `forwarded` = `{from, from_name, to, cc, subject, date}` for **every** forwarded mail (header block under a forward
  marker, en/nl/de labels, or an attached `message/rfc822`), not only team forwarders. Existing `forwarded_by`,
  `from`, `header_from` and `_real_sender` logic stay exactly as they are.
- `meta_v: 2` marker.
- Lists capped at 50 addresses; addresses lower-cased; names cleaned and capped.

**Backfill**: one idempotent, resumable, tenant-scoped job (DBOS workflow, deterministic id per batch) re-parses the
stored raw mail for rows without `meta_v >= 2` and **adds only the new keys**; it never rewrites an existing key. Rows
whose raw mail is gone are counted and skipped. Assumption to confirm: `raw_events.payload` keeps the Gmail message
including `raw` (the model serializes it); if not, the backfill re-fetches via the Gmail port for live mailboxes.

## Slice B: context for Astra and agents
- `MemoryMessage` (`pipeline/page_memory.py`) gains `to`, `cc`, `bcc`, `forwarded`, `flags`; filled in
  `pipeline/page_conversation.py`; rendered in `pipeline/page_memory_lines.py` on the same single-line message line:
  `... | from X | to a, b (+2) | cc c | bcc d | forwarded by X, originally from Y to Z | flags newsletter, auth-fail | subject ...`.
  At most 5 addresses per field then `+N`; every field capped; the line is still dropped whole, oldest first, by the
  existing budget. `flags`: `newsletter` (list_id/unsubscribe), `automated` (auto_submitted), `auth-fail`,
  `bcc-to-us`.
- The Understand and Proposer context use the same helper (no second renderer). Where they render a thread is for the
  builder to find; one function, tested once.
- Prompts are immutable: if a prompt describes the message-line format, publish a new `vN` via `/new-prompt-version`
  and prove it on the golden set; otherwise none.

## Slice C: smarter send (ADR 0023)
- **Reply-all suggestions.** The action-detail API for a gmail `reply_draft` returns
  `suggested = {cc: [...]}`: (To ∪ Cc of the message being answered) minus the chosen To, our mailboxes and team
  addresses, capped at 20. Computed on read from the DB, **never stored on the action row, never read by the sender**.
  The dialog shows them prefilled as removable chips in Cc. What is in the fields at his click is sent through the
  existing typed `cc` path, unchanged.
- **Forward-aware To.** When the answered message was forwarded (`forwarded_by` or `forwarded`), the API returns
  `to_options` (original sender, forwarder, Reply-To address) with role labels. The dialog defaults to today's
  derived address and lets him pick another; a pick that differs is sent as the existing typed `owner_to`.
- **Cc by name.** "Reply and cc Thomas": a reply proposal may carry `cc_contacts` (names only, no addresses). The
  server resolves each to the one saved contact with that name (ambiguous or unknown: dropped and said so, same rule as
  `compose_to`) and returns the address as a suggestion. Still only a suggestion until his click.
- **Forward.** New `compose` variant: `forward_of=<message id>` plus `compose_to` resolved as today. `forward_of` is
  set server-side from the item he has open / the concierge page focus and validated: same `company_id`, a Gmail
  message. The model never supplies it as free input. The draft is `Fwd: <subject>` (repeated prefixes collapsed), his
  note, then a quoted block (`---------- Forwarded message ----------`, From/Date/Subject/To/Cc from stored meta, then
  the stored text). Attachments are the message's `AttachmentRow`s, loaded by the sender through the existing
  `attachment_ids` path; over Gmail's 25 MB total, the send is blocked with a clear reason. A new thread (no
  `thread_ref`, no In-Reply-To). Cc/Bcc via the dialog as usual. A "Forward" button in the mail view calls the same
  server path as Astra.
- **Sender changes** are limited to building the forward (subject, body, attachments from the DB) and re-reading
  `forward_of` from the action row, re-checked under the same company before the claim. Pause, approval,
  `draft_version`, cap, `sends.idempotency_key` and `assert_tenant` apply unchanged. `gmail_target.py` is not loosened.
- **ADR 0023** records: suggestions are server-derived and visible; `forward_of`; `cc_contacts` resolution.

## Testing and gates
RED first per slice. A: fixtures for plain, forwarded (Gmail/Apple, en/nl/de), attached rfc822, sent-with-Bcc, hostile
headers; assert `from`/thread routing unchanged against existing fixtures; backfill idempotency and "never overwrites".
B: line rendering, caps, drop order, injection (header text cannot break the line or the delimiters). C: suggestion
derivation, never persisted, sender ignores them; forward builds the right MIME and attachments; cross-tenant
`forward_of` refused; Playwright/Vitest for the modal. G1 each task; G2 for A (db) and C (sender, api); reviewer every
slice; `estateos-security` on C and on any parsing of external input in A. Docs: PROGRESS, hld, security.md, ADR 0023.

## Left to the builder
Exact key and field names beyond those above, regexes for forward-block labels, caps for each field, prompt version
number, UI wording and chip layout, whether the forward button ships in C or is a follow-up if it grows.
