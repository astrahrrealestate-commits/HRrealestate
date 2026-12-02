# ADR 0023: Keep the owner's words, and make Done undoable

Status: accepted (2026-12-02)

## Context

Three ways Harjot lost a draft:

1. **Done by mistake.** `POST /threads/{id}/done` expires the case's pending reply approvals and the page drops the
   draft at once. There was no way back.
2. **Failed or unconfirmed send.** A refused send kept the text only in a component ref; a reload lost it. An
   unconfirmed one cleared the box. An approved draft whose send failed is hidden by the thread list (the approval is
   decided), so the words existed only on that screen.
3. **A failed Done** said "marked done locally": the thread looked closed while the server still had it open.

## Decision

1. **Undo Done.** The done `case_events` row carries `payload.expired_approvals` (migration 0065), the approvals
   Done expired. `POST /threads/{id}/reopen` (`pipeline/case_done.py`) puts the case back in the state before Done and
   those approvals (and their actions and "approve this" tasks) back to pending. A draft only comes back while it still
   answers the thread: not if mail arrived on the thread after Done (the tenant's reply opened a new case, or he
   answered from Gmail), not if the action has a newer draft version or the case a newer reply draft, and not if it
   was replaced before Done. Then the state is restored and the answer says the drafts were not (`draftsRestored`).
   A case the system closed after his last Done is reopened to `open` with nothing restored. Done and Undo lock the
   case row, so they take turns. Waits and promise tasks that Done closed are not reopened. `closed` stays terminal in `contracts/case_state.py`: reopening is
   the owner undoing his own click, so it does not go through `transition`.
2. **UI.** Done shows a 10 s "Undo" toast; a done thread shows "Reopen" where "Done" was. A failed Done reverts the
   row and says nothing changed.
3. **His text survives.** `lib/composerDrafts.ts` keeps the text in the reply box per thread in `localStorage`
   (14 days). It is written when he types or edits, and when a send is refused, fails or is unconfirmed. It is removed
   on a confirmed send, a reject, logout and when the signed-in profile changes. An unconfirmed send leaves the text
   in the box with a warning to check the thread first.

## Consequences

- This is the one place ADR 0018's "nothing in browser storage" has an exception: only text he wrote, never tenant
  messages or server data, and it is wiped on logout. A shared browser profile can show it until then.
- Sending the kept text of an unconfirmed send goes through the typed-reply path, which has its own idempotency key,
  not the approved draft's. The warning is the guard; a second click is his own.
- Not done here: typed text does not follow him to another device. That needs a table and API; revisit if he asks.
