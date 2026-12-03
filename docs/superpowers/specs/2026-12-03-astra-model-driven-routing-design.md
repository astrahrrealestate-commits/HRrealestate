# Astra: the model decides, the code verifies

Date: 2026-12-03 · Status: approved. As built, `depth` is `needs_research` plus a `deep` flag ([ADR 0026](../../adr/0026-astra-plan-choices-decide.md)).

## Why
Astra goes to a client who will word things any way they like, in Dutch or English. Today the planner (a model) decides
what a question needs, and `api/agent/routes.py` then second-guesses it with keyword and pattern checks: a document
shortcut on "pdf" or "clause" that skips the planner and stores no turn, case cards attached when the text contains
"first" or "repair", quote cards on "bill", a street pattern that can replace the whole answer, and answers containing
"which" or "sorry" overwritten by canned draft text. Each guess that is wrong still looks like an answer. Astra also
looks in more places than a question needs, which costs time and tokens.

## Goals
- No keyword or pattern over the owner's words decides what Astra does, where it looks or what it shows.
- A question about a mail, a document, a record, a date or a rule starts in that place.
- Every failure is said plainly. Nothing is guessed, and nothing is replaced silently.
- Simple questions are quick; heavy ones stay inside the turn budget (ADR 0025).

## Not goals
- A single tool-using agent without a planner.
- Changing who may send: drafts still need the owner's approval (CLAUDE.md invariant 5).
- The "partial" QA results that need new abilities (look something up and then draft it in one turn).
- Patterns outside Astra's answering (the owner channel's commands, mail ingestion).

## Must not happen
- A keyword fallback returning under another name, for example when the model is down.
- A source choice that becomes a dead end.
- Weaker output protection.

## Approaches
| | What | Trade-off | |
|---|---|---|---|
| A | The planner returns structured choices; code verifies them and builds the answer from verified rows | Large change, new prompt version, real-model testing | **Chosen** |
| B | One agent with all tools, no planner | Less code; simple questions slower and less predictable; actions harder to hold back | Rejected |
| C | Only delete the checks | Small; cards vanish and Astra still does not know where to look | Rejected |

## Design

### 1. What the planner returns
Added to the plan (`contracts/concierge.py`, prompt `concierge/v14`), kept flat because Gemini refuses deep schemas:

| Choice | Values | Replaces |
|---|---|---|
| `depth` | `direct` (answered from what was shown), `lookup`, `research` | the single `needs_research` flag |
| `look_in` | any of mail, documents, records, cases, calendar, web | the research loop searching everywhere |
| `show_cases` | up to 3 case ids from the lists it was shown | keyword-triggered case and quote cards |
| `not_matched` | names or addresses in the message that match nothing it was shown | the street pattern |
| `channel` | email, WhatsApp, or none asked | the channel patterns |
| calendar step | show or book, plus the person and property meant, as references | the calendar patterns |
| mail step | new mail or reply, and reply-all | the new-mail and reply-all patterns |

Several drafts are several steps; ranking questions are answered in `reply`. Both are prompt rules proven by the
golden set, not code corrections. Greetings and "done #ref" go through the planner like everything else.

Email addresses the owner types for To, Cc or Bcc are still read from his own text by code (ADR 0022): a recipient
never comes from model output.

### 2. Looking in the right place
The research run is offered the tools for `look_in`. The other tools stay hidden until a chosen lookup has returned,
then become available, so a wrong first choice costs one lookup, not the answer. This is one run inside the same
budget. `lookup` allows 2 lookups and about 25 s; `research` allows 5 and the 75 s of ADR 0025.

### 3. What happens when something cannot be verified
| What fails | What Astra does |
|---|---|
| The plan does not fit its shape | The model is told why and asked again (twice at most). Still wrong: "I could not process that, nothing was done." |
| A case, person, property or task reference does not check out | That step does not run; the others do. Astra asks one question and offers the closest real matches from the company's records. A foreign id and a made-up id get the same reply |
| A named property or person is not in the records | Says so for that part, offers close matches, keeps the rest of the answer |
| The chosen places hold no answer | Widens once (section 2). Still nothing: says what was checked and that nothing was found |
| Looked things up but cites no real source | The claims are replaced by "I could not find that" and what was searched (today's behaviour) |
| The AI model is unavailable | Says so; nothing is done; no guessing |
| Time runs out | Says what was checked and asks to narrow the question |

**Limit of verification.** Code can prove that a reference exists, belongs to this company, that a recipient comes
from the database, that a cited source was really returned and that an action is allowed. It cannot prove that the
model understood the question, or that every sentence matches its source. A valid but wrong answer stays possible.
Against that: source chips on researched answers, approval before any send, and the acceptance runs below.

### 4. What is removed and what stays
Removed from Astra's path: the document shortcut; the ranking and several-drafts corrections; the keyword case and
quote cards; the contractor override; the street scoping pattern; the canned draft overwrite; the phrase list that
detects an empty answer (step results carry success or failure instead); the keyword view labels, suggestion filter,
table titles and fallback answers; the calendar, channel, new-mail and reply-all patterns; the greeting table and the
direct task command. The response is assembled from step results in small modules, leaving the route thin.

Stays, because it protects data and does not guess intent: redaction of ids and contact or bank details, injection
screening, reply screening, read-only SQL validation, send gates.

### 5. Speed
Every question still pays one planner call, so that call must be quick: a smaller prompt (fewer cases in full, the
rest as an index) and a fast model for the planner (`CONCIERGE_MODEL`), picked by measurement. Proposed targets, to be
confirmed against the first real run: direct answers typically under 6 s, lookups under 20 s, research under 75 s.

## Delivery
1. **Remove guessing:** new plan choices for cards, names, channel, calendar and mail; delete the checks; failure
   replies of section 3.
2. **Right place, right depth:** `look_in`, `depth`, hidden-until-needed tools.
3. **Faster planner:** prompt size and model, from measurements.

Each step: failing tests first, `make check`, the concierge golden set with new cases (same request in several
wordings, Dutch and English), review and security review, then the stage question pack.

**Pass bar before the client gets it:** pass rate at least the current 75.1%, no gateway timeouts, no empty answers,
no wrong action taken, latency and tokens per question reported against today's.

## Risks
- Removing the checks may expose planner mistakes they hid; the golden set must cover each removed check first.
- A flatter but longer plan schema may need Gemini's prompted-output mode.
- Without the real-model runs none of this can be called proven.

Rollback: each step is its own commit; the planner prompt version is pinned in code.

## Needed from the owner
- Approval to spend Gemini credit on golden-set and measurement runs.
- The 233-question pack and its results file.

## Left to the builder
Module layout, exact field names, wording of the failure replies (Dutch and English).
