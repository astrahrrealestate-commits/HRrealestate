"""Every web source Astra cites is labelled by the server: official, reference or unverified.

The label comes from the page's host, never from the model, and a look-alike host is never trusted.
"""

import pytest

from app.contracts.sourced_answer import Source
from app.superagent.source_trust import OFFICIAL, REFERENCE, UNVERIFIED, web_notice, web_trust, with_trust


@pytest.mark.parametrize(
    "url",
    [
        "https://wetten.overheid.nl/BWBR0005290/2024-01-01",
        "https://www.huurcommissie.nl/huurders/huurverhoging",
        "https://www.rijksoverheid.nl/onderwerpen/huurwoning",
        "https://www.belastingdienst.nl/box3",
        "https://omgevingswet.overheid.nl/regels",
        "https://uitspraken.rechtspraak.nl/details?id=ECLI:NL:HR:2020:1",
        "https://ec.europa.eu/eurostat",
    ],
)
def test_government_and_legal_bodies_are_official(url: str) -> None:
    assert web_trust(url) == OFFICIAL


@pytest.mark.parametrize(
    "url",
    [
        "https://www.funda.nl/huur/amsterdam",
        "https://www.pararius.nl/huurwoningen/amsterdam",
        "https://www.nvm.nl/wonen/marktinformatie",
        "https://www.hornbach.nl/shop/cv-ketel",
        "https://www.verenigingeigenhuis.nl/advies",
    ],
)
def test_market_and_trade_sites_are_references(url: str) -> None:
    assert web_trust(url) == REFERENCE


@pytest.mark.parametrize(
    "url",
    [
        "https://random-blog.example/huurrecht",
        "https://wetten.overheid.nl.evil.example/BWBR0005290",  # the trusted name is only a prefix of the host
        "https://evil-wetten.overheid.nl/x",  # and only part of the first label
        "https://example.test/?next=https://wetten.overheid.nl/",  # the trusted name is in the query
        "https://user@evil.example/@wetten.overheid.nl",
        "not a url",
        "",
    ],
)
def test_everything_else_and_look_alikes_are_unverified(url: str) -> None:
    assert web_trust(url) == UNVERIFIED


def test_the_host_match_ignores_case() -> None:
    assert web_trust("https://WETTEN.Overheid.NL/x") == OFFICIAL


def test_a_notice_counts_each_kind_and_says_to_verify() -> None:
    note = web_notice([OFFICIAL, OFFICIAL, REFERENCE, UNVERIFIED])
    assert note == (
        "Found online: 2 official, 1 reference, 1 unverified. "
        "Official sources are government and legal bodies; reference sources are market or trade sites; "
        "unverified sources are anything else. Check the source before you rely on it."
    )


def test_a_notice_leaves_out_kinds_that_are_not_there() -> None:
    assert web_notice([OFFICIAL]).startswith("Found online: 1 official. ")
    assert "reference sources are" not in web_notice([OFFICIAL])
    assert web_notice([]) == ""


def test_a_replayed_source_stored_before_labels_existed_is_labelled_from_its_host() -> None:
    old = [
        Source(kind="web", ref="https://wetten.overheid.nl/x", label="BW"),
        Source(kind="web", ref="https://blog.example/y", label="Blog"),
        Source(kind="message", ref="m1", label="Anna"),
        Source(kind="web", ref="https://www.funda.nl/z", label="Funda", trust="unverified"),  # already labelled: kept
    ]
    got = with_trust(old)
    assert [(s.ref, s.trust) for s in got] == [
        ("https://wetten.overheid.nl/x", "official"),
        ("https://blog.example/y", "unverified"),
        ("m1", None),
        ("https://www.funda.nl/z", "unverified"),
    ]
