"""Every route that starts analysis and drafting is rate limited per signed-in owner and bounds its free text."""

import pytest
from fastapi.routing import APIRoute
from pydantic import ValidationError

from app.api.contacts import routes as contacts
from app.api.inbox import routes as inbox
from app.api.v1.session_limits import draft_limit

PATHS = (
    "/{contact_id}/messages/{message_id}/generate-drafts",
    "/{contact_id}/whatsapp/generate-drafts",
    "/{contact_id}/messages/{message_id}/enhance",
    "/{contact_id}/whatsapp/enhance",
    "/threads/{case_id}/enhance",
)


@pytest.mark.parametrize("path", PATHS)
def test_drafting_routes_are_rate_limited(path: str) -> None:
    routes = [
        r for r in (*contacts.router.routes, *inbox.router.routes) if isinstance(r, APIRoute) and r.path.endswith(path)
    ]
    assert routes
    assert all(any(d.dependency is draft_limit for d in r.dependencies) for r in routes)


def test_free_text_is_bounded() -> None:
    with pytest.raises(ValidationError):
        contacts.GenerateDraftsRequest(guidance="x" * 601)
    with pytest.raises(ValidationError):
        contacts.EnhanceContactDraftRequest(current_text="x" * 8001)
