"""The units and people a plan's `place` and `person` name: found in the company's own rows by their words. None or
several is for the caller to say: never a guess."""

import re
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.enums import PersonKind
from app.db.models import Person, Unit

_TOKEN = re.compile(r"[a-z0-9]+")


def words_of(text: str) -> set[str]:
    return set(_TOKEN.findall(text.lower()))


def units_matching(session: Session, company_id: UUID, place: str) -> list[Unit]:
    """The units whose address or label holds every word of `place`: "Prinsengracht 99" is never "Prinsengracht 1"."""
    wanted = words_of(place)
    units = session.scalars(select(Unit).where(Unit.company_id == company_id, Unit.valid_to.is_(None))).all()
    return [u for u in units if wanted and wanted <= words_of(f"{u.address or ''} {u.label or ''}")]


def people_named(session: Session, company_id: UUID, name: str) -> list[Person]:
    """Every contact whose display name holds every word of `name`, unclassified senders included."""
    wanted = words_of(name)
    people = session.scalars(select(Person).where(Person.company_id == company_id, Person.valid_to.is_(None))).all()
    return [p for p in people if wanted and wanted <= words_of(p.display_name or "")]


def people_matching(session: Session, company_id: UUID, name: str) -> list[Person]:
    """The classified contacts among them. An unclassified sender (anyone who mailed once, under a name they chose) is
    never an invitee or a recipient."""
    return [p for p in people_named(session, company_id, name) if p.kind != PersonKind.other]


def people_of_trade(session: Session, company_id: UUID, trade: str) -> list[Person]:
    """The contractors whose recorded trade holds every word of `trade` (the planner's reading of "the plumber"); the
    records decide, never the owner's words."""
    wanted = words_of(trade)
    people = session.scalars(select(Person).where(Person.company_id == company_id, Person.valid_to.is_(None))).all()
    return [p for p in people if wanted and p.kind == PersonKind.contractor and wanted <= words_of(p.trade or "")]
