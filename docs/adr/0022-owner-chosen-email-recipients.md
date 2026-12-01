# ADR 0022 — Owner-chosen email recipients and brand-new mail

Date: 2026-12-01. Status: accepted (on `dev`).

## Context
Harjot could not add a Cc, could not change who an email goes to, and could not send an email Astra drafted to a
contact who had not written first: the sender only replied inside an existing thread to the case contact. The
dashboard also said "Dispatched" as soon as the approval was recorded, before the sender had run.

Invariant 5 said a tenant-facing send goes only to the case's own identity, re-derived from the database.

## Decision
1. The signed-in owner may type **To** (email only), **Cc** and **Bcc** in the send dialog. The API stores them on the
   action row (`owner_to`, `cc`, `bcc`) only on the click that first approves the draft. A repeat click cannot change
   or remove them (409 if it names others) and a new draft version starts without them. No model schema has these
   fields (`extra="forbid"`), and the Super Agent cannot approve or send.
2. The sender reads them from the action row, validates each address, and re-reads the row in `assert_tenant`
   immediately before the claim, so a plan that differs from the row is refused.
3. A typed To replaces the address only. The thread is chosen as before (the case contact's own message, with the
   shared-case guard), so a case with no usable contact message still sends nothing.
4. When he leaves To alone, the dialog reports what it showed (`shown_to`). If the derived recipient differs, nothing
   is sent and he is asked to type the To. The dialog prefills from an address field, never from a display name.
5. A brand-new mail (`compose`) goes to `compose_to`: the directory address of the one saved contact his own words
   name. Nobody, several, or an `other` person means Astra asks. The planner's case id plays no part, and the draft
   gets its own case. It is re-checked to be a current identity of that contact.
6. Pause, approval, draft version, the hourly tenant cap and `sends.idempotency_key` apply as before. A send with a
   typed To or Cc/Bcc counts towards the cap even when To is an owner address.
7. `GET /api/inbox/actions/{id}/delivery` (inbox section only) reports what the sender did. The dashboard says "Sent"
   only for `sent`; copy-ready text delivered to the owner is `to_owner`.

## Consequences
- A mistyped or malicious address entered in an authenticated owner session now receives mail. A stolen session could
  previously only send to the case contact; it can now send to any address, limited by `decide_limit` and the hourly
  cap, which counts sends, not recipients (at most 20 each of Cc and Bcc).
- `outbound_mode` is not a barrier against the dialog: its "Send Live" sets `send_mode=send`, which already overrode
  draft mode before this ADR. That now also applies to typed recipients and new mail.
- `sends.target` records the To. Cc and Bcc are recorded on the action row only.
- A new mail has no thread to search, so duplicate protection rests on the `sends` claim; an ambiguous failure is
  reported, never retried.
- An approval the sender blocked stays used: the owner asks for a new draft.
- "email the lawyer" without a name, or a contact still classed `other`, now asks instead of guessing.
