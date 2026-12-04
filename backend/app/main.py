"""ASGI app factory. Run: `uvicorn app.main:create_app --factory`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dbos import DBOSClient
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from sqlalchemy import Engine

import app
from app.api import agent, calendar, chats, contacts, dashboard, health, inbox, maintenance, properties, tenants
from app.api.deps import WorkflowClient
from app.api.v1 import auth as dashboard_auth
from app.api.v1.ratelimit import RateLimiter
from app.api.v1.router import api_v1_router
from app.api.webhooks import gmail as gmail_webhook
from app.api.webhooks import google_chat as google_chat_webhook
from app.api.webhooks import whatsapp as whatsapp_webhook
from app.channels import registry
from app.channels.gmail.push import PushVerifier
from app.channels.google_chat.verifier import ChatVerifier
from app.core.logging import configure_logging, get_logger
from app.core.settings import Settings, get_settings
from app.core.startup import assert_production_safe
from app.core.telemetry import init_telemetry
from app.db.session import make_engine
from app.llm.runtime import instrument_agents
from app.storage.ports import ObjectStorage
from app.translation.ct2 import Ct2Translator
from app.translation.ports import Translator

log = get_logger(__name__)

LOCAL_SPA_ORIGINS = ["http://localhost:3000", "http://127.0.0.1:3000"]
GZIP_MIN_BYTES = 1000
GZIP_LEVEL = 6  # most of level 9's saving at a fraction of its CPU


def _cors_origins(settings: Settings) -> list[str]:
    """The allowlist (DASHBOARD_CORS_ORIGINS); with none set, only the local SPA in dev. Never a wildcard: CORS with

    credentials and `*` would let any site send the dashboard's CSRF header."""

    if settings.dashboard_cors_origins:
        return list(settings.dashboard_cors_origins)

    return LOCAL_SPA_ORIGINS if settings.env == "dev" else []


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    workflow_client: WorkflowClient | None = None,
    gmail_push_verifier: PushVerifier | None = None,
    google_chat_verifier: ChatVerifier | None = None,
    id_token_verifier: dashboard_auth.IdTokenVerifier | None = None,
    storage: ObjectStorage | None = None,
    translator: Translator | None = None,
    translator_en_nl: Translator | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    assert_production_safe(settings)

    registry.assert_channels_ready(settings)

    configure_logging(settings.env)

    init_telemetry(settings)  # before routes are built: Sentry patches FastAPI request handlers at init
    instrument_agents(settings)  # LLM spans → Langfuse for API-hosted Super Agent runs

    owns_engine = engine is None

    resolved_engine = engine or make_engine(settings.sqlalchemy_url)

    @asynccontextmanager
    async def lifespan(api: FastAPI) -> AsyncIterator[None]:
        api.state.engine = resolved_engine

        api.state.settings = settings

        api.state.storage = storage

        # In prod, translation is offloaded to the worker (`translation.translate`) so the API stays lightweight.
        if settings.env == "prod":
            api.state.translators = {
                **({"en": translator} if translator is not None else {}),
                **({"nl": translator_en_nl} if translator_en_nl is not None else {}),
            }
        else:
            api.state.translators = {  # keyed by target language; each model loads on first use
                "en": translator or Ct2Translator(settings.translation_model_dir),
                "nl": translator_en_nl or Ct2Translator(settings.translation_model_dir_en_nl, engine="opus-mt-en-nl"),
            }

        api.state.workflow_client = workflow_client or DBOSClient(
            system_database_url=settings.dbos_database_url, lazy=True
        )

        api.state.gmail_push_verifier = gmail_push_verifier or registry.gmail_push_verifier(settings)

        api.state.google_chat_verifier = google_chat_verifier or registry.google_chat_verifier(settings)

        api.state.id_token_verifier = id_token_verifier or dashboard_auth.dashboard_verifier(settings)

        yield

        if workflow_client is None:
            api.state.workflow_client.destroy()

        if owns_engine:
            resolved_engine.dispose()

    api = FastAPI(
        title="EstateOS",
        version=app.__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.env != "prod" else None,
        openapi_url="/openapi.json" if settings.env != "prod" else None,
        redoc_url=None,
    )

    api.state.rate_limiter = RateLimiter()

    api.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins(settings),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Thread lists are ~180 KB of repetitive JSON and are re-polled; event streams are left uncompressed by Starlette.
    api.add_middleware(GZipMiddleware, minimum_size=GZIP_MIN_BYTES, compresslevel=GZIP_LEVEL)

    from app.api.auth import google_routes, login_routes

    api.include_router(google_routes.router)
    api.include_router(login_routes.router)

    api.include_router(health.router)

    api.include_router(agent.router)

    api.include_router(calendar.router)

    api.include_router(api_v1_router)

    api.include_router(dashboard.categories_router)

    api.include_router(dashboard.reminders_router)

    api.include_router(dashboard.router)

    api.include_router(inbox.router)

    api.include_router(chats.router)

    api.include_router(maintenance.router)

    api.include_router(properties.router)

    api.include_router(tenants.documents_router)  # before the router with `/{tenant_id}`: more specific paths first
    api.include_router(tenants.router)
    api.include_router(contacts.directory_router)
    api.include_router(contacts.router)

    api.include_router(whatsapp_webhook.router)

    api.include_router(whatsapp_webhook.router, prefix="/api")

    api.include_router(gmail_webhook.router)

    api.include_router(gmail_webhook.router, prefix="/api")

    api.include_router(google_chat_webhook.router)

    api.include_router(google_chat_webhook.router, prefix="/api")

    return api
