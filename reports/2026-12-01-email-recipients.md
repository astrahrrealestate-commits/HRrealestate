# 2026-12-01 — To/Cc/Bcc, brand-new mail, honest send status

Harjot reported: no way to add Cc or change To, Astra's drafts could not be sent, and Astra "still thinking" after
about five minutes. Design: [ADR 0022](../docs/adr/0022-owner-chosen-email-recipients.md).

## Done
- To/Cc/Bcc in the send dialog; brand-new mail can be sent; "Sent" only when the sender says so.

## Not done
- **Slowness.** `SUPER_AGENT_DEADLINE_SEC=270` allows an answer to run almost five minutes. Lowering it makes Astra
  give up sooner rather than answer faster: needs a product decision and a reproduction.
- `outbound_mode=draft` does not stop "Send Live" (`send_mode=send`). Older than this change; needs the owner's
  decision before stage or prod.
- The new-mail body is still the owner's instruction inside a greeting template.
- Contacts classed `other` (lawyer, VvE, utility) cannot be composed to.
- `docs/PROGRESS.md` was left alone: it had uncommitted edits in the main checkout.

## What slowed us down, and what would have caught it
- Cc/Bcc reached `dev` with no tests and no review, and it kept recipients across draft versions. A test requirement
  on any diff under `app/sender/` would have caught it.
- "Approved" was shown as "sent" because no test asserted the dashboard's wording against the sender's outcome;
  `sendOutcome` now has one.
- The first version of this change passed 4200 unit tests and G2 while two reviewers each found two blockers. The
  review passes are not optional for send paths.
- `ruff --fix` run from the repo root with `--config backend/pyproject.toml` edited a committed migration. Run ruff
  from `backend/` (or `make quick`) only.
