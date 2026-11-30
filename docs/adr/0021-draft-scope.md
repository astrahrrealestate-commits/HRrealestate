# 0021 — Draft urgent mail and mail from people, not only what triage says needs a reply

Status: accepted (user, 2026-11-30). Amends [0014](0014-sender-roles-after-intent.md): `urgency` and `sender_role` now
also decide whether an optional draft is made (nothing else about the case flow).

## Context
Only mail that triage marked `requires_reply` was drafted. On stage about half of the open cases waiting on Harjot had
no draft for that reason, urgent ones among them, and he found too few drafts.

## Decision
`app.pipeline.draft_scope.wants_draft` decides what is drafted without being asked, for live mail and `draft-open`:
- mail that needs a reply (unchanged), or
- urgent or emergency mail, or mail from a tenant, contractor, legal sender, VvE or prospect.

This widening is email only. Spam, suspicious mail, automated addresses and WhatsApp stay as triage judged them.

A draft made only because of the second rule is optional: no retry and no "could not draft" notice, and a missing or
empty reply stores nothing but an escalation. It is researched like any other. The rule only widens drafting: triage's
stored verdict, case state and inbox labels are unchanged, and every draft still waits for his approval.

## Consequences
- More model and research calls per day, and more cards waiting for approval; some will be short closing replies.
- A case that was FYI shows in Needs You once it has a waiting draft.
- `sender_role` is the model's guess: a wrong guess costs one unwanted draft, never a send.
- An optional draft that came to nothing stores no action, so a later `draft-open` run asks the model again.
- A failed model call on an optional draft still leaves the "could not draft" notice.
- Automatic out-of-office replies from a person are not detected; no daily model budget or call cap is set on stage.
- Rollback: return `und.requires_reply` from `wants_draft`.
