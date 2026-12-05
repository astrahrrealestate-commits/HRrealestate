"""Shared multi-item outcome contract and generic confirmation/tweak checkpoint parser for Super Agent."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal


@dataclass(frozen=True)
class BatchCounts:
    matched: int
    acted: int
    skipped_existing: int = 0
    skipped_ineligible: int = 0
    remaining: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "matched": self.matched,
            "acted": self.acted,
            "skipped_existing": self.skipped_existing,
            "skipped_ineligible": self.skipped_ineligible,
            "remaining": self.remaining,
            # Back-compat keys for bulk-draft consumers
            "drafted": self.acted,
            "already_drafted": self.skipped_existing,
            "skipped_no_reply": self.skipped_ineligible,
        }


@dataclass(frozen=True)
class BatchItem:
    id: str
    label: str
    first_line: str
    view_url: str
    approval_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "case_id": self.id,
            "label": self.label,
            "first_line": self.first_line,
            "view_url": self.view_url,
        }
        if self.approval_id is not None:
            out["approval_id"] = self.approval_id
        return out


@dataclass(frozen=True)
class CheckpointParse:
    action: Literal["all", "top3", "cancel", "tweak"]
    guidance: str | None = None
    skip_terms: tuple[str, ...] = ()
    only_terms: tuple[str, ...] = ()


_CONFIRM_ALL_RE = re.compile(
    r"^(confirm(\s+all(\s+\d+)?)?|yes|go\s+ahead|proceed|do\s+all|draft\s+all(\s+\d+)?|"
    r"chase\s+all(\s+\d+)?|close\s+all(\s+\d+)?|ja|ga\s+door)$"
)
_TOP3_RE = re.compile(r"^(draft\s+|chase\s+|close\s+)?(only\s+)?(the\s+)?top\s*3(\s+only)?$")
_CANCEL_RE = re.compile(r"^(cancel|stop|no|never\s*mind|annuleer|nee)$")
_SKIP_RE = re.compile(r"\b(?:skip|without|exclude|not|behoudens|zonder)\s+([a-z0-9@._-]+(?:\s+[a-z0-9@._-]+)?)", re.I)
_ONLY_RE = re.compile(r"\bonly\s+(?:do\s+)?([a-z0-9@._-]+(?:\s+[a-z0-9@._-]+)?)", re.I)
_TWEAK_RE = re.compile(
    r"\b(?:confirm|go\s+ahead|proceed|draft|chase|make\s+(?:it|them)|keep\s+(?:it|them)|"
    r"shorter|formal|friendly|politer|firmer|dutch|english|nederlands|mention|include|add)\b",
    re.I,
)


def parse_checkpoint_reply(query: str) -> CheckpointParse | None:
    """Parse a follow-up to a saved `pending_checkpoint`: confirm all, top 3, cancel, or inline tweaks."""
    low = " ".join(query.casefold().strip().split())
    if not low:
        return None
    if _TOP3_RE.fullmatch(low):
        return CheckpointParse(action="top3")
    if _CANCEL_RE.fullmatch(low):
        return CheckpointParse(action="cancel")
    if _CONFIRM_ALL_RE.fullmatch(low):
        return CheckpointParse(action="all")

    skip_terms = tuple(m.group(1).strip().casefold() for m in _SKIP_RE.finditer(low) if m.group(1).strip())
    only_terms = tuple(m.group(1).strip().casefold() for m in _ONLY_RE.finditer(low) if m.group(1).strip())
    if skip_terms or only_terms or _TWEAK_RE.search(low):
        cleaned = _SKIP_RE.sub("", query).strip(" ,.;")
        return CheckpointParse(
            action="tweak",
            guidance=cleaned or None,
            skip_terms=skip_terms,
            only_terms=only_terms,
        )
    return None


def filter_candidate_dicts(raw_candidates: Sequence[Any], parsed: CheckpointParse) -> list[dict[str, Any]]:
    """Filter saved checkpoint candidate dicts by `skip_terms` and `only_terms`."""
    out = []
    for row in raw_candidates:
        if not isinstance(row, dict):
            continue
        hay = str(row.get("label") or "").casefold()
        if parsed.only_terms and not any(term in hay for term in parsed.only_terms):
            continue
        if parsed.skip_terms and any(term in hay for term in parsed.skip_terms):
            continue
        out.append(row)
    return out


def build_batch_data(
    items: list[BatchItem],
    counts: BatchCounts,
    *,
    approval_ids: list[str] | None = None,
    view_all_url: str | None = None,
    view_all_label: str | None = None,
    suggestions: list[str] | None = None,
) -> dict[str, Any]:
    """Standard `StepResult.data` payload for multi-item intents."""
    serialized = [item.to_dict() for item in items]
    data: dict[str, Any] = {
        "approval_ids": approval_ids
        if approval_ids is not None
        else [i.approval_id for i in items[:3] if i.approval_id],
        "batch_items": serialized,
        "bulk_items": serialized,
        "counts": counts.to_dict(),
    }
    if view_all_url:
        data["view_all_url"] = view_all_url
    if view_all_label:
        data["view_all_label"] = view_all_label
    if suggestions:
        data["suggestions"] = suggestions
    return data
