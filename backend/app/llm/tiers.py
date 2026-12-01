"""Two model tiers (M13): the quality tier writes what Harjot reads and sends, the fast tier does the triage."""

from typing import Literal

Tier = Literal["quality", "fast"]

# Only what Harjot reads or sends: the drafts and Astra's research loop. Draft research (every claim is checked against
# the page word for word) and person memory are extraction work and stay fast (ADR 0019).
QUALITY_AGENTS: frozenset[str] = frozenset({"proposer", "super_agent_research"})
# Astra's answers Harjot reads: the fast model and caps, but the same reasoning level as his drafts (ADR 0019).
READ_BY_OWNER: frozenset[str] = frozenset({"concierge", "owner_qa", "doc_qa"})
# Long inputs on the fast tier: they keep the long timeout (a deployment sets the short one to 30 s, and Gemini then
# answers a scanned or long document with 504 Deadline expired).
SLOW_AGENTS: frozenset[str] = frozenset({"person_memory", "doc_reader", "doc_ocr", "doc_classifier", "quote_reader"})
# The owner waits on these. A deployment's shorter LLM_TIMEOUT_SEC never cuts them below this: the planner takes 19 to
# 28 s in prod, and Gemini answers 504 Deadline expired at 30 s.
INTERACTIVE_AGENTS: frozenset[str] = frozenset({"concierge", "owner_qa", "query_agent"})
INTERACTIVE_TIMEOUT_SEC = 60.0


def tier_of(agent_name: str) -> Tier:
    return "quality" if agent_name in QUALITY_AGENTS else "fast"
