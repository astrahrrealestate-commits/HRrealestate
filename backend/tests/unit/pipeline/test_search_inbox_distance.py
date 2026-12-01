"""Inbox search keeps only close meaning-only hits with a real embedding model; the fake one has no real distances."""

from app.core.settings import Settings
from app.pipeline.concierge_reads import MEANING_ONLY_DISTANCE, distance_limit


def _settings(embedding_model: str) -> Settings:
    return Settings(database_url="postgresql+psycopg://u:p@h/db", _env_file=None, embedding_model=embedding_model)  # type: ignore[arg-type]


def test_a_real_embedding_model_gets_the_distance_limit() -> None:
    assert distance_limit(_settings("openai:text-embedding-3-small")) == MEANING_ONLY_DISTANCE == 0.45


def test_the_fake_embedding_model_gets_none() -> None:
    assert distance_limit(_settings("fake")) is None
