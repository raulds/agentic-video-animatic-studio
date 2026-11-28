"""Testes com Postgres e Redis de verdade, mas num banco só de teste e sem chamar o Gemini.

- Banco: STUDIO_TEST_DATABASE_URL (padrão: o mesmo do compose, banco `studio_test`). O nome PRECISA
  terminar em `_test`: assim um teste nunca apaga dados reais.
- Redis: o mesmo servidor, banco 15 e stream próprio.
- Agentes, vozes e imagens no modo sem custo (STUDIO_FAKE_MODELS=1).

    podman-compose up -d && uv run pytest
"""

import os

DB_URL = os.environ.get("STUDIO_TEST_DATABASE_URL",
                        "postgresql+psycopg://studio:studio@localhost:5432/studio_test")
if not DB_URL.rsplit("/", 1)[-1].endswith("_test"):
    raise SystemExit(f"STUDIO_TEST_DATABASE_URL precisa apontar para um banco *_test (veio {DB_URL})")
os.environ.update({
    "DATABASE_URL": DB_URL,
    "REDIS_URL": os.environ.get("STUDIO_TEST_REDIS_URL", "redis://localhost:6379/15"),
    "EVENTS_STREAM": "studio.events.test",
    "STUDIO_FAKE_MODELS": "1",
    "GEMINI_API_KEY": "fake",
    "FREESOUND_API_KEY": "",
    "PYDANTIC_AI_NO_BANNER": "1",
})

import pytest  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402


def _create_database() -> None:
    url = make_url(DB_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database})
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database(tmp_path_factory):
    """Banco zerado e migrado uma vez por rodada; dados e arquivos em pastas temporárias."""
    from alembic import command
    from alembic.config import Config

    from studio.config import ROOT, settings
    from studio.db.models import Base

    _create_database()
    engine = create_engine(DB_URL)
    with engine.begin() as conn:
        Base.metadata.drop_all(conn)
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    engine.dispose()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    settings.data_dir = tmp_path_factory.mktemp("data")
    settings.library_dir = tmp_path_factory.mktemp("library")
    settings.default_client = "exemplo"   # independe do DEFAULT_CLIENT do seu .env
    from studio import events
    events._redis().delete(settings.events_stream)
    yield


@pytest.fixture(autouse=True)
def no_queue(monkeypatch):
    """Os testes executam os jobs na mão (ver helpers.run_story): nada vai para o Dramatiq."""
    import uuid

    from studio import tasks
    from studio.pipeline import development
    for actor in ("agent_task", "image_task", "audio_task", "render_task"):
        monkeypatch.setattr(getattr(tasks, actor), "send", lambda *a, **k: None)
    # a bíblia é escrita na hora (o worker da fila "series" faria a mesma coisa)
    monkeypatch.setattr(tasks.series_task, "send", lambda sid, feedback=None, kind="bible":
                        development.run_bible_job(uuid.UUID(sid), feedback, kind))


@pytest.fixture
def client_id():
    from studio.pipeline import development
    return development.upsert_client("exemplo")
