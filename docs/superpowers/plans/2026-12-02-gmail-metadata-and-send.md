# Gmail metadata, mail-chain context and fuller send: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Store full Gmail envelope and forward metadata, show it to Astra and the agents, and add reply-all Cc suggestions, forward-aware To choice and a forward action, without loosening ADR 0022.

**Architecture:** New header facts go into `MessageRow.meta` (JSONB, no migration) from a new `channels/gmail/envelope.py` and an extended `forward.py`. One helper renders them for Astra and the agents. Send help is derived on read from stored headers and shown in `SendConfirmModal`; the sender never reads suggestions. Forward is a `compose` action carrying `forward_of`, built server-side and re-checked by the sender.

**Tech Stack:** Python 3.12, stdlib `email`, SQLAlchemy 2, FastAPI, pytest (`make test-unit`, `make test-int`), Next.js + vitest (`make frontend-test`).

**Spec:** [docs/superpowers/specs/2026-12-02-gmail-metadata-and-send-design.md](../specs/2026-12-02-gmail-metadata-and-send-design.md)

## Global Constraints
- No DB migration; new facts are `meta` keys, omitted when empty. `meta_v: 2` marks a row parsed by this plan.
- `_real_sender` routing, `forwarded_by`, `from`, `header_from`, thread and case linking are unchanged.
- Header text is hostile: `clean_header`, single line, lists capped at 50 addresses, addresses lower-cased.
- Recipients and `forward_of` never come from model output. The sender never reads `suggested_*` keys.
- Invariants 4, 5, 6, 8, 9 of CLAUDE.md. Published prompts are immutable (new `vN` only).
- Modules < 300 lines, functions < 40 lines. `mime.py` is already 312 lines: put new parsing in new modules.
- Gates: `make quick` per task; `make check` for A4 and C; `estateos-reviewer` per slice; `estateos-security` for A (external input) and C.
- Commit only when Harjot's user asks; branch `dev`; never push to `origin`/Seedicon (push rule in memory).
- Fixtures under `tests/fixtures/recorded` are immutable: build raw mail in tests with `tests/unit/channels/gmail/mailbuilder.py` (Task A1).

## Review Focus
1. Huge or hostile headers (10 000 To addresses, NUL bytes, `|` and look-alike characters in display names): capped, single-line, line format not breakable. Tests in A1 and B1.
2. Mail with no `Authentication-Results`, no Date or no To: keys omitted, nothing raises, routing unchanged. Test in A1/A3.
3. Nested forwards (`Fwd: Fwd:`) and a forward inside a reply chain: only the first marker's block is used; subject prefixes collapse. Tests in A2 and C5.
4. Reply-all where To/Cc holds our mailbox (with `+tag`), a team address or the chosen To: none suggested. Test in C1.
5. Forward of a mail with no attachments, over the size cap, from another tenant, or from WhatsApp: refused with a plain reason. Tests in C5/C7.

---

## Slice A: ingest and backfill

### Task A1: Envelope parsing module

**Files:**
- Create: `backend/app/channels/gmail/envelope.py`, `backend/tests/unit/channels/gmail/mailbuilder.py`, `backend/tests/unit/channels/gmail/test_envelope.py`
- Modify: `backend/app/channels/gmail/parsed.py`, `backend/app/channels/gmail/mime.py` (`_parse`, `_headers_only`)

**Interfaces:**
- Produces: `Envelope` frozen dataclass in `parsed.py`: `bcc: list[str]`, `date: datetime | None`, `delivered_to: list[str]`, `list_id: str | None`, `list_unsubscribe: str | None`, `auto_submitted: str | None`, `importance: str | None`, `auth: dict[str, str]` (keys `spf|dkim|dmarc`, values `pass|fail|none`). `ParsedEmail.envelope: Envelope = Envelope()`.
- Produces: `envelope.read_envelope(msg: EmailMessage) -> Envelope` (never raises).
- Produces: `mailbuilder.raw_mail(**headers: str, body: str = "hi") -> bytes` with `To`/`Cc` etc. passed as `to=`, `cc=`... mapping to RFC headers.

- [ ] **Step 1: Write failing tests** in `test_envelope.py`: `test_bcc_date_and_delivered_to`, `test_auth_results_parsed` (`Authentication-Results: mx; spf=pass; dkim=fail; dmarc=none` gives `{"spf":"pass","dkim":"fail","dmarc":"none"}`), `test_no_auth_header_gives_empty_auth`, `test_list_unsubscribe_takes_first_https_or_mailto` (`<mailto:a@x.nl>, <https://x.nl/u>` gives `mailto:a@x.nl`), `test_hostile_headers_capped` (10 000 To-style addresses in Bcc gives `len(bcc) == 50`; a NUL byte and newline in `List-Id` are gone), `test_bad_date_is_none`.
- [ ] **Step 2: Run** `cd backend && uv run pytest tests/unit/channels/gmail/test_envelope.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `read_envelope` in `envelope.py` using `_addresses`-style helpers (move `_header`/`_addresses` from `mime.py` into `envelope.py` and import them back, which also shrinks `mime.py`). `Date` via `email.utils.parsedate_to_datetime`, converted to UTC, `None` on error. `auth` takes only the first `Authentication-Results` header and only `spf|dkim|dmarc=<word>` tokens, unknown words map to `none`.
- [ ] **Step 4: Wire** `_parse` to set `envelope=read_envelope(msg)`; `_headers_only` leaves the default.
- [ ] **Step 5: Run** the new test file and `tests/unit/channels/gmail`. Expected: PASS, existing inbound tests unchanged.

### Task A2: Forward header block (all forwards)

**Files:**
- Modify: `backend/app/channels/gmail/forward.py`, `backend/app/channels/gmail/parsed.py`, `backend/app/channels/gmail/mime.py`
- Test: `backend/tests/unit/channels/gmail/test_forward_block.py`

**Interfaces:**
- Produces: `ForwardedHeader` frozen dataclass in `parsed.py`: `from_addr: str | None`, `from_name: str | None`, `to: list[str]`, `cc: list[str]`, `subject: str | None`, `date: str | None`.
- Produces: `forward.forwarded_header(full_text: str) -> ForwardedHeader | None`; `ParsedEmail.forwarded: ForwardedHeader | None`. Existing `origin_from_text`, `forwarded_recipients`, `forwarded_from`, `forwarded_from_name` keep their behaviour (implement them on top of the new function).

- [ ] **Step 1: Failing tests** (build `full_text` strings): Gmail block (`From/Date/Subject/To/Cc`), Dutch labels (`Van/Datum/Onderwerp/Aan`), German (`Von/Datum/Betreff/An`), nested `Fwd: Fwd:` (only the first marker's block is read, the subject keeps one `Fwd:` collapsed later by C5, here stored verbatim and capped at 200 chars), a block with no `To:`, a block with a 3 000-char To line (capped to 50 addresses), no marker gives `None`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/channels/gmail/test_forward_block.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `forwarded_header` reading the same `_HEADER_LINES` window under the first `FORWARD_MARKERS` match; label sets per language; values through `clean_header`. For an attached `message/rfc822` (`_attached_origin` in `mime.py`) fill the same dataclass from the inner message's `From/To/Cc/Subject/Date` headers; prefer it over the text block.
- [ ] **Step 4: Run** the new file plus `tests/unit/channels/gmail/test_inbound.py`. Expected: PASS (forward fixtures `gmail_forward`, `german_forward`, `rfc822_attachment` unchanged).

### Task A3: Store the new keys at ingest

**Files:**
- Modify: `backend/app/channels/gmail/inbound.py` (`to_message`, metadata dict)
- Test: `backend/tests/unit/channels/gmail/test_inbound_envelope.py`

**Interfaces:**
- Consumes: `ParsedEmail.envelope`, `ParsedEmail.forwarded`, `ParsedEmail.reply_to`.
- Produces `meta` keys: `bcc`, `bcc_to_us` (bool, inbound only), `sent_date` (ISO UTC string), `reply_to` (list of addresses), `delivered_to`, `list_id`, `list_unsubscribe`, `auto_submitted`, `importance`, `auth` (dict), `forwarded` (`{"from","from_name","to","cc","subject","date"}` with empty values omitted), `meta_v: 2`.

- [ ] **Step 1: Failing tests** with `raw_mail`: `test_new_keys_present_for_inbound`; `test_bcc_to_us_true_when_mailbox_in_neither_to_nor_cc` and `_false_when_in_cc` and `_compares_untagged` (`box+tag@x` counts as `box@x`); `test_sent_mail_keeps_bcc` (label `SENT`); `test_forward_meta_for_non_team_forwarder` (From is not in `forwarders`, forward block present: `meta["forwarded"]["from"]` set, `meta["from"]` and `meta.get("forwarded_by")` exactly as before); `test_routing_unchanged_for_existing_fixtures` (run `plain`, `gmail_forward`, `german_forward`, `sent_by_owner`, `forged_from_self` through `to_message` and assert `sender_identity`, `meta["from"]`, `meta.get("forwarded_by")`, `meta.get("header_from")` equal the pre-change values hard-coded from the current outputs); `test_no_auth_and_no_date_omit_keys`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/channels/gmail/test_inbound_envelope.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the extra keys in `inbound.py` (a helper `_envelope_meta(parsed, mailbox, outbound) -> dict[str, Any]` keeps `to_message` under 40 lines). Empty values stay filtered by the existing comprehension.
- [ ] **Step 4: Run** `make quick`. Expected: green; fix any snapshot under `tests/unit/channels/gmail/__snapshots__` only if it lists `meta` keys (update it knowingly and say so).

### Task A4: Backfill job for stored mail

**Files:**
- Create: `backend/app/workflows/mail_meta_backfill.py`, `backend/app/workflows/mail_meta_backfill_cli.py`
- Test: `backend/tests/integration/test_mail_meta_backfill.py`

**Interfaces:**
- Consumes: `to_message` (A3), `GmailMailbox.get_message`, the structure of `app/workflows/reattribute.py` and `reattribute_cli.py` (one-off, reads Gmail again, one transaction, dry run rolls back).
- Produces: `backfill_mail_meta(engine, mailbox: GmailMailbox, company_id: UUID, *, dry_run: bool, limit: int = 500) -> Report` with `Report(updated: int, unavailable: int, skipped: int)`.

- [ ] **Step 1: Failing integration tests** with the fake mailbox (`app/channels/gmail/fake.py`): rows without `meta_v >= 2` get only the new keys; **every existing key is byte-identical afterwards**; second run updates 0; a message the mailbox no longer has counts as `unavailable`; a dry run changes nothing; another company's rows are untouched.
- [ ] **Step 2: Run** `uv run pytest tests/integration/test_mail_meta_backfill.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** by selecting gmail `MessageRow`s of the company in batches ordered by `id`, re-reading by `provider_msg_id`, computing `to_message` metadata, and merging only keys absent from the row. Write `meta_v: 2` last. CLI mirrors `reattribute_cli` flags (`--company`, `--dry-run`, `--limit`).
- [ ] **Step 4: Run** `make check`. Expected: green. Note in the PR that the prod mail reset ([2026-12-01 spec](../specs/2026-12-01-prod-mail-reset-design.md)) reloads from Gmail anyway, so this job matters for dev/stage and any prod mail kept.
- [ ] **Step 5: Run `estateos-reviewer` and `estateos-security`** on the slice A diff; fix blockers.

---

## Slice B: context for Astra and agents

### Task B1: One helper that turns message meta into line parts

**Files:**
- Create: `backend/app/pipeline/page_envelope.py`
- Test: `backend/tests/unit/pipeline/test_page_envelope.py`

**Interfaces:**
- Consumes: `meta` keys from A3.
- Produces: `META_KEYS: tuple[str, ...]` (the keys read: `to cc bcc forwarded forwarded_by from list_id list_unsubscribe auto_submitted auth bcc_to_us`); `envelope_columns() -> list[Label[Any]]` (one labelled `MessageRow.meta[key]` column per key, label `m_<key>`); `meta_from_row(row: Any) -> dict[str, Any]` (inverse); `envelope_parts(meta: Mapping[str, Any]) -> list[str]`, each part one `label value` string such as `to a@x.nl, b@x.nl (+2)`, `cc c@x.nl`, `bcc d@x.nl`, `forwarded by A, originally from B to C`, `flags newsletter, auth-fail`.
- Rules: at most 5 addresses per field then `(+N)`; every value normalised (`app.llm.render.normalise`), `|`, `<`, `>` removed, one line, each address capped at 254 and never cut (drop it whole if longer); flags: `newsletter` (`list_id` or `list_unsubscribe`), `automated` (`auto_submitted` not `no`), `auth-fail` (any of `auth` values is `fail`), `bcc-to-us`.

- [ ] **Step 1: Failing tests:** `test_to_cc_bcc_capped_with_more_count` (8 To addresses gives `to` with 5 and `(+3)`); `test_forwarded_part` (`forwarded_by` plus `forwarded.from` and `forwarded.to`); `test_flags` (each of the four, and none for a plain mail); `test_hostile_values_cannot_break_the_line` (a display name or address with `|`, newline, `<`, and a look-alike of `|` yields parts with no `|` and no newline); `test_empty_meta_gives_no_parts`; `test_meta_from_row_roundtrip`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/pipeline/test_page_envelope.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the module (JSON null columns are skipped). Keep `_unpiped` semantics identical to `page_conversation._unpiped`; import `one_line` from `app.pipeline.page_text`.
- [ ] **Step 4: Run** the test file. Expected: PASS.

### Task B2: Message line shows the envelope

**Files:**
- Modify: `backend/app/pipeline/page_conversation.py` (`MemoryMessage`, `_numbered`, `_message`), `backend/app/pipeline/page_memory_lines.py` (`_about`)
- Test: `backend/tests/unit/pipeline/test_page_memory.py` (extend), `backend/tests/unit/pipeline/test_page_facts.py` (extend)

**Interfaces:**
- Consumes: `envelope_columns`, `meta_from_row`, `envelope_parts` (B1).
- Produces: `MemoryMessage.envelope: tuple[str, ...] = ()` (the parts); rendered after `from`, before `subject`: `... | from X | to a (+2) | cc c | forwarded by X, originally from Y | flags newsletter | subject S | files F | text T`.

- [ ] **Step 1: Failing tests:** a gmail message with `to`, `cc`, `forwarded_by` renders `to ...`, `cc ...`, `forwarded by ...` on its one line; WhatsApp message unchanged (no envelope parts); with 30 long messages the facts text still respects `MAX_PAGE_FACTS` and the existing drop order (envelope never survives when its message line is dropped; directory facts and waits stay); `_numbered` still issues one query (assert via the existing query-count helper in `test_page_memory.py`).
- [ ] **Step 2: Run** `uv run pytest tests/unit/pipeline/test_page_memory.py tests/unit/pipeline/test_page_facts.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement:** add `*envelope_columns()` to `_numbered`; fill `MemoryMessage.envelope` in `_message` from `envelope_parts(meta_from_row(row))`; extend `_about` to emit the parts between sender and subject.
- [ ] **Step 4: Run** the two test files, then `make quick`. Expected: green.

### Task B3: Understand and Proposer see the same fields

**Files:**
- Modify: the renderer(s) that print a stored message to the Understand and Proposer prompts. Find them first: `grep -rn '"subject"\|meta.get("cc")\|from_name' backend/app/llm backend/app/pipeline | grep -v test`.
- Test: next to each renderer's existing test.

**Interfaces:**
- Consumes: `envelope_parts(meta)` (B1). No second formatter.

- [ ] **Step 1: Find** each renderer (expected: `llm/render.py` and the propose/understand context builders) and list them in the commit message.
- [ ] **Step 2: Failing test per renderer:** a message with `cc` and `forwarded_by` shows `cc ...` and `forwarded by ...` inside the existing `<message>`-style data delimiters, and a hostile value cannot close the delimiter (use the existing injection test pattern in `tests/unit/pipeline/test_injection_scan.py`).
- [ ] **Step 3: Run** them. Expected: FAIL.
- [ ] **Step 4: Implement** by appending `envelope_parts` to each renderer's per-message header line; no change to message text handling.
- [ ] **Step 5: Run** `make quick`. Expected: green.

### Task B4: Prompt wording (only if a prompt describes the line)

**Files:**
- Inspect: `backend/app/llm/prompts/v12/*.md` for the `msg NN | direction | channel | ...` description.

- [ ] **Step 1:** `grep -rn "msg " backend/app/llm/prompts/` to see whether any prompt documents the line format.
- [ ] **Step 2:** If none does, record "no prompt change" in `docs/PROGRESS.md` and stop.
- [ ] **Step 3:** If one does, run `/new-prompt-version` for that agent: new `vN+1` text says `to/cc/bcc/forwarded/flags` are facts about who is in the loop and that `flags auth-fail` means do not trust the claimed sender; golden-set `make eval agent=<name> version=vN+1` passes at least as well as the old version.
- [ ] **Step 4: Run `estateos-reviewer`** on the slice B diff.

## Slice C: smarter send (ADR 0023)

The spec says "action-detail API"; the dialog actually gets its data from the thread-detail response (`routes.py` builds `msgs_data` with per-message `to`/`cc`), so suggestions are added there. Same intent: derived on read, never stored on the approval path.

### Task C1: Reply-all suggestions and To options (backend)

**Files:**
- Create: `backend/app/api/inbox/reply_options.py`, `backend/tests/unit/api/test_reply_options.py`
- Modify: `backend/app/api/inbox/routes.py` (thread-detail response, next to `msgs_data`; add one key, no logic)
- Test: extend the existing thread-detail API test (find with `grep -rn "api/inbox/threads" backend/tests`)

**Interfaces:**
- Produces: `ToOption(role: Literal["original","forwarder","reply_to"], address: str)`; `ReplyOptions(suggested_cc: tuple[str, ...], to_options: tuple[ToOption, ...])`; `reply_options(meta: Mapping[str, Any], *, to: str, own: Collection[str], extra_cc: Sequence[str] = ()) -> ReplyOptions`.
- Response key on the thread: `replyOptions: {suggestedCc: string[], toOptions: [{role, address}]}`, from the newest incoming Gmail message; `to` is the address the composer prefills; `own` is `own_addresses(session, company_id)` plus the team addresses ingestion treats as ours (see `ingestion/process.py` near `company_mailboxes`).

- [ ] **Step 1: Failing tests:** `test_suggests_to_and_cc_minus_to_own_and_sender` (answered mail To `box@x, thomas@y`, Cc `notary@z, a@b`, sender `s@q`, chosen To `s@q`: suggests `thomas@y`, `notary@z`, `a@b`); `test_own_with_plus_tag_and_team_excluded`; `test_cap_20`; `test_extra_cc_first_and_deduped`; `test_to_options_for_forwarded_mail` (`forwarded_by` and `from` give roles `forwarder` and `original`); `test_single_option_gives_empty_to_options`; `test_reply_to_option_when_reply_to_differs`; `test_thread_detail_has_reply_options` (API test, company-scoped: another company's thread gives 404 as before).
- [ ] **Step 2: Run** `uv run pytest tests/unit/api/test_reply_options.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** with canonical address compare (`_untagged` rule from `inbound.py`, lower-case). No DB access in `reply_options`; the route does the reads.
- [ ] **Step 4: Run** the new tests and `make quick`. Expected: green.

### Task C2: Cc by name from the owner's own words

**Files:**
- Create: `backend/app/pipeline/concierge_cc.py`, `backend/tests/unit/pipeline/test_concierge_cc.py`
- Modify: the `draft_reply` handler in `backend/app/pipeline/concierge_proposals.py` (find: `grep -n "def draft_reply" backend/app/pipeline/*.py`)
- Test: `backend/tests/unit/sender/test_suggestions_ignored.py`

**Interfaces:**
- Produces: `cc_from_words(session: Session, company_id: UUID, words: str) -> CcNames` with `CcNames(addresses: tuple[str, ...], unresolved: tuple[str, ...])`. Reads only the owner's text after a `cc` token (en `cc`, nl `in cc`/`cc`), split on `,`, `and`, `en`, `&`; each name goes through the same resolver `compose_mail` uses (`_named_contact`, then the person's current Gmail identity); ambiguous or unknown is `unresolved`.
- Produces: the created reply action gets `payload["suggested_cc"] = [addresses]` (server-set, like the existing `suggested_to`), and the step summary names unresolved people ("I could not find Thomas in your contacts").

- [ ] **Step 1: Failing tests:** one saved contact with a Gmail identity gives its address; two contacts with the same first name gives `unresolved`; contact without email gives `unresolved`; `words` without `cc` gives empty; another company's contact is never found; `test_sender_ignores_suggested_cc` (an approved action whose payload has `suggested_cc` and no typed `cc` builds a plan with `draft.cc == ()`); `test_approve_without_typed_cc_sends_no_cc` (API approve route).
- [ ] **Step 2: Run** the three files. Expected: FAIL.
- [ ] **Step 3: Implement** `cc_from_words`; call it in `draft_reply` after the action row is created, writing `suggested_cc` and appending the unresolved note to the summary. Add `suggested_cc` to nothing in `OWNER_RECIPIENT_KEYS` (it is not a recipient key).
- [ ] **Step 4: Run** the files and `make quick`. Expected: green.
- [ ] **Step 5:** feed the pending draft's `suggested_cc` into `reply_options(..., extra_cc=...)` in the thread-detail route (C1 wiring) and extend `test_thread_detail_has_reply_options` for it.

### Task C3: Dialog shows and confirms the suggestions

**Files:**
- Create: `frontend/src/lib/replyOptions.ts`, `frontend/src/lib/replyOptions.test.ts`
- Modify: `frontend/src/lib/api.ts` (thread type: `replyOptions`), `frontend/src/components/inbox/Composer.tsx` (pass props), `frontend/src/components/common/SendConfirmModal.tsx`

**Interfaces:**
- Produces: `initialCc(suggested: string[]): string` (comma-joined, deduped, case-insensitive); `toChoice(options: {role: string; address: string}[], picked: string): {typed: string | null}` returning `typed: null` when `picked` equals the prefilled To (so `shownTo` semantics stay).
- `SendConfirmModal` props gain `suggestedCc?: string[]` and `toOptions?: {role: string; address: string}[]`. Cc input starts as `initialCc(suggestedCc)` and resets with the other inputs on open; the user can edit or clear it; whatever text is in the field at click goes through the existing `parseList` and `buildRecipients` path. A role-labelled `<select>` appears above To only when `toOptions.length > 1` ("Original sender", "Forwarded by", "Reply-To").

- [ ] **Step 1: Failing vitest tests** in `replyOptions.test.ts`: `initialCc` dedupes and joins; `toChoice` returns `typed: null` for the default and the picked address otherwise; in `emailRecipients.test.ts` add: prefilled Cc text is returned as `recipients.cc`; clearing it returns `[]`.
- [ ] **Step 2: Run** `make frontend-test`. Expected: FAIL.
- [ ] **Step 3: Implement** helpers and modal changes; label the prefilled Cc with a muted "suggested from the thread" hint so it is obviously editable.
- [ ] **Step 4: Run** `make frontend-test` and `make frontend-build`. Expected: green.
- [ ] **Step 5: Run `estateos-reviewer`** on C1–C3.

### Task C4: Forward builder

**Files:**
- Create: `backend/app/pipeline/forward_mail.py`, `backend/tests/unit/pipeline/test_forward_mail.py`
- Modify: `backend/app/contracts/common.py` (add `MAX_FORWARD_BYTES = 18 * 1024 * 1024` beside `MailAttachment`; base64 inflates by a third, so this stays under Gmail's 25 MB; the spec's "25 MB" means the encoded size)

**Interfaces:**
- Produces: `class ForwardRefusedError(EstateOSError)`; `ForwardDraft(subject: str, quote: str, attachment_ids: tuple[UUID, ...], total_bytes: int)`; `forward_subject(stored: str | None) -> str`; `build_forward(session: Session, company_id: UUID, message_id: UUID) -> ForwardDraft`.
- `forward_subject`: strips repeated `Fwd:`, `Fw:`, `WG:`, `Doorgestuurd:` and `Re:` prefixes then returns `Fwd: <rest>`; `Fwd:` alone when empty.
- `quote`: `---------- Forwarded message ----------` then `From:`, `Date:` (meta `sent_date`, else `sent_at` UTC), `Subject:`, `To:`, `Cc:` (omitted when empty) from stored meta, a blank line, then `meta["full_text"]` else the row text, capped at 20 000 chars, all through `clean_text`.
- Refusals (plain reasons): message not found or other company ("message not found"), channel not Gmail ("only email can be forwarded"), attachments over the cap ("attachments are too large to forward by email").

- [ ] **Step 1: Failing tests:** `test_subject_collapses_prefixes` (`Re: Fwd: Fw: Heizung` gives `Fwd: Heizung`); `test_quote_uses_stored_headers`; `test_attachments_listed_in_stable_order`; `test_no_attachments_ok`; `test_over_cap_refused`; `test_other_company_refused`; `test_whatsapp_message_refused`; `test_hostile_text_has_no_control_chars`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/pipeline/test_forward_mail.py -q` (uses the DB fixtures other pipeline tests use; if a test needs Postgres, put it in `tests/integration/` and say so). Expected: FAIL.
- [ ] **Step 3: Implement.** Every query filters by `company_id` (invariant 4).
- [ ] **Step 4: Run** the file. Expected: PASS.

### Task C5: Forward action (Astra and API)

**Files:**
- Create: `backend/app/pipeline/forward_action.py`, `backend/app/api/inbox/forward.py`, `backend/tests/unit/pipeline/test_forward_action.py`, `backend/tests/unit/api/test_forward_route.py`
- Modify: `backend/app/pipeline/concierge_base.py` (`Ctx.focus_message_id: UUID | None = None`), `backend/app/pipeline/concierge_proposals.py` (`compose_mail`), `backend/app/api/agent/routes.py` (set `focus_message_id` where `Ctx(` is built), router registration for `api/inbox/forward.py` (find with `grep -rn "include_router" backend/app/api`)

**Interfaces:**
- Consumes: `build_forward` (C4), the contact lookup and approval opening used by `compose_mail`.
- Produces: `create_forward_action(session: Session, company_id: UUID, message_id: UUID, person_id: UUID, note: str, now: datetime) -> tuple[ActionRow, UUID]` returning the action and its approval id. Payload: `ReplyDraftPayload` dump plus `compose: True`, `compose_to` (the person's current Gmail identity), `forward_of: str(message_id)`, `attachment_ids: [str, ...]`, `subject: forward.subject`, body variant `f"{note}\n\n{forward.quote}"` (one variant if the contract allows it, else the same text in the number of slots it requires). A new case for the person, as `compose_mail` does. Raises `ForwardRefusedError` for no email address on file.
- Route: `POST /api/inbox/messages/{message_id}/forward`, body `{contact_id: UUID, note: str = ""}` (max 2000), returns `{action_id, approval_id, case_id}`; owner-authenticated like the other inbox routes; refusals map to 422 with the plain reason.
- Astra: in `compose_mail`, words containing `forward`, `fwd`, `doorsturen` or `stuur door` plus `ctx.focus_message_id` plus a named contact call `create_forward_action`; with no focus message the step asks "Which mail should I forward? Open it first." `ctx.focus_message_id` comes from the stored page state (the mail he has open; for a thread page, its newest Gmail message), never from model output.

- [ ] **Step 1: Failing tests:** action payload has `forward_of`, `compose_to`, attachment ids of that message only; approval opened; case created for the person; contact without email refused; `compose_mail` with focus and "forward this to <contact>" creates a forward, without focus asks; "email <contact> about heating" (no forward word) still composes as before; route 404/422 on other company's message or contact; route requires auth like its siblings.
- [ ] **Step 2: Run** the two files. Expected: FAIL.
- [ ] **Step 3: Implement.** `forward_of` is written only here, never copied from a request or model field; keep `compose_mail` under 40 lines per function by moving the branch into `forward_action.py`.
- [ ] **Step 4: Run** both files and `make quick`. Expected: green.

### Task C6: Sender builds and re-checks the forward

**Files:**
- Create: `backend/app/sender/gmail_forward.py`, `backend/tests/unit/sender/test_gmail_forward.py`
- Modify: `backend/app/sender/gmail_reply.py` (`email_plan`), `backend/app/sender/tenant_plans.py` (`_approved_target`)
- Test: `backend/tests/integration/test_send_forward.py`

**Interfaces:**
- Produces: `assert_forward(session: Session, action: ActionRow) -> None`, raising `SendBlockedError` unless, when `payload["forward_of"]` is set: the action `is_new_mail`; the message exists in `action.company_id`, is Gmail; every `attachment_ids` entry is an `AttachmentRow` of that message and company; their `size_bytes` sum is at most `MAX_FORWARD_BYTES`. No `forward_of` is a no-op.
- Called from `email_plan` (so draft and send modes both build only after the check) and from `_approved_target` (the pre-claim re-read), next to the existing Cc/Bcc re-check.

- [ ] **Step 1: Failing tests:** forward of another tenant's message blocked; attachment id from a different message blocked; over-cap blocked with the plain reason; `forward_of` on a non-compose action blocked; valid forward builds a plan with `draft.thread_id == ""`, no `in_reply_to`, subject from the payload, `attachment_ids` as approved, `cc`/`bcc` from the action row; integration: send mode with the fake Gmail sends one MIME with the quoted block and the attachments, and a second run does not send twice (`sends.idempotency_key`); the claim is refused if the action row's `attachment_ids` changed after the plan was built.
- [ ] **Step 2: Run** `uv run pytest tests/unit/sender/test_gmail_forward.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `assert_forward` and the two call sites. `gmail_target.py` is not edited.
- [ ] **Step 4: Run** `make check`. Expected: green.
- [ ] **Step 5: Run `estateos-security`** on C4–C6 (tenant scoping of `forward_of` and attachments, no model-sourced recipient, typed To/Cc/Bcc unchanged).

### Task C7: Forward button in the mail view

**Files:**
- Create: `frontend/src/lib/forwardApi.ts`, `frontend/src/lib/forwardApi.test.ts`, `frontend/src/components/inbox/ForwardModal.tsx`
- Modify: `frontend/src/components/inbox/InboxConversationView.tsx` (a Forward action on each Gmail message)

**Interfaces:**
- Produces: `forwardMessage(messageId: string, contactId: string, note: string): Promise<{actionId: string; approvalId: string; caseId: string}>` calling the C5 route; `ForwardModal` reuses the contact search `InboxComposeModal.tsx` uses and, on success, opens the new case's thread, where the draft shows in the normal composer and `SendConfirmModal`.

- [ ] **Step 1: Failing vitest:** `forwardMessage` posts `{contact_id, note}` to `/api/inbox/messages/{id}/forward` and maps errors to the server's reason.
- [ ] **Step 2: Run** `make frontend-test`. Expected: FAIL.
- [ ] **Step 3: Implement** the API helper, modal and button (Gmail messages only).
- [ ] **Step 4: Run** `make frontend-test` and `make frontend-build`. Expected: green.
- [ ] **Step 5 (check in a browser):** `make up seed frontend`, open a thread with an attachment, forward it to a saved contact, confirm the card shows `Fwd:`, the quoted block and the attachment, and that nothing is sent until the dialog's send click. Report what you saw; if you cannot run it, say so.

### Task C8: ADR, docs and review

**Files:**
- Create: `docs/adr/0023-suggested-recipients-and-forward.md`
- Modify: `docs/adr/0022-owner-chosen-email-recipients.md` (one line "amended by 0023"), `docs/PROGRESS.md`, `docs/hld.md` (mail metadata and forward flow), `docs/standards/security.md` (suggestions are never read by the sender; `forward_of` rule), the spec (note the thread-detail location and the 18 MB raw cap)

- [ ] **Step 1:** write ADR 0023: suggestions derived server-side from stored headers and shown, never persisted on the approval path except `suggested_cc` from the owner's own words and never read by the sender; To options use the existing typed `owner_to`; `forward_of` set server-side and re-checked by the sender; 18 MB raw cap.
- [ ] **Step 2:** update the other docs listed.
- [ ] **Step 3:** run `make check`, then `estateos-reviewer` and `estateos-security` on the full diff; fix blockers.
- [ ] **Step 4:** `/retro` (CLAUDE.md self-improvement loop) and a dated file in `reports/`.

---

## Self-review notes
- Spec coverage: store whitelist (A1–A3), backfill (A4), Astra/agent context (B1–B3), prompt (B4), reply-all suggestions and forward-aware To (C1, C3), Cc by name (C2), forward with attachments from Astra and button (C4–C7), ADR and docs (C8).
- Spec deviations, both stated in C: suggestions come from the thread-detail response, and the size cap is 18 MB raw.
- Open facts the first task that touches them must confirm: whether Gmail's raw format returns `Bcc` on sent mail (A1/A3 test uses a built message; confirm once with `make gmail-pull` on the test mailbox); the exact name and location of the Understand/Proposer renderers (B3).

---
