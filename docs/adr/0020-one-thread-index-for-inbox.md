# 0020. One thread index for the inbox list, tabs, filters and badge counts

Date: 2026-11-29 · Status: accepted (user: every dashboard filter, category and urgency must work).

## Context
- The server paged 20 cases and the page then applied tabs, "who", multi-select filters and option counts to those 20.
  Matches on later pages never showed; options with no match on page one were hidden.
- "Needs you" was written twice (SQL for the badge, Python for the thread) and the two disagreed with each other and
  with the browser.

## Decision
- `app/api/inbox/thread_facts.py` loads one light row per thread of the company (columns only, no message bodies).
  `listing.py` filters, sorts, pages and counts those rows; only the page returned is hydrated.
- The status and read rules are one pure module, `app/context/thread_state.py`, used by the list, the badge counts and
  the thread itself.
- `/api/inbox/threads` takes comma lists and returns `facets`, `tabCounts` and exact `total` / `has_more`.
- A decision (approved or rejected reply) answers only the mail that existed when its draft was made. A dismissed
  draft stays in "needs you".
- A wait remembers the one card its ladder drafted (`waits.chaser_action_id`, migration 0064). An answer or the next
  step expires exactly that card; matching by time and type expired unrelated tenant drafts and escalations.

## Alternatives
- SQL for every filter and facet: the sender kind comes from `resolve_sender_label` (Python); a SQL copy would be a
  second definition, which caused this.
- A stored `case_status` column kept by the pipeline: faster, but needs a migration, a backfill and an update at every
  write path.

## Consequences
- Each list or stats request reads one row per message of the company. Fine at today's volume (thousands); when it is
  not, store the facts on the case and keep the same pure rules.
- Known edge: "answered" compares the draft's creation time with the mail's own send time, so a mail sent before a
  draft but received after it, that gets no draft of its own, counts as answered.
