"""Painel, saúde do sistema e biblioteca de sons (leitura)."""

import time

import tempfile
from pathlib import Path
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from studio import events, sounds
from studio.api import schemas as S
from studio.api import views
from studio.config import settings
from studio.db import session

router = APIRouter(tags=["sistema"])

HEARTBEATS = "dramatiq:__heartbeats__"     # zset do RedisBroker do Dramatiq: worker → último sinal (ms)
ALIVE_MS = 60_000


@router.get("/dashboard", response_model=S.Dashboard)
def dashboard():
    with session() as s:
        return views.dashboard(s)


def _postgres() -> S.ServiceStatus:
    try:
        with session() as s:
            s.execute(text("SELECT 1"))
        return S.ServiceStatus(ok=True, detail="ok")
    except Exception as e:
        return S.ServiceStatus(ok=False, detail=f"sem conexão: {type(e).__name__}")


def _redis_checks() -> tuple[S.ServiceStatus, S.ServiceStatus, S.ServiceStatus]:
    try:
        r = events._redis()
        r.ping()
    except Exception as e:
        down = S.ServiceStatus(ok=False, detail=f"sem conexão: {type(e).__name__}")
        unknown = S.ServiceStatus(ok=False, detail="Redis fora do ar")
        return down, unknown, unknown
    redis_ok = S.ServiceStatus(ok=True, detail="ok")
    orch = (S.ServiceStatus(ok=True, detail="ouvindo os eventos") if events.alive("orchestrator")
            else S.ServiceStatus(ok=False, detail="parado: rode uv run studio up --web"))
    now_ms = int(time.time() * 1000)
    alive = r.zcount(HEARTBEATS, now_ms - ALIVE_MS, "+inf")
    workers = (S.ServiceStatus(ok=True, detail=f"{alive} worker(s) ativo(s)") if alive
               else S.ServiceStatus(ok=False, detail="parados: rode uv run studio up --web"))
    return redis_ok, orch, workers


@router.get("/system/health", response_model=S.Health)
def health():
    pg = _postgres()
    rd, orch, workers = _redis_checks()
    fake = settings.studio_fake_models
    gemini = (S.ServiceStatus(ok=True, detail="modo sem custo (não chama o Gemini)") if fake
              else S.ServiceStatus(ok=bool(settings.gemini_api_key),
                                   detail="chave configurada" if settings.gemini_api_key
                                   else "GEMINI_API_KEY vazia no .env"))
    freesound = S.ServiceStatus(ok=bool(settings.freesound_api_key),
                                detail="chave configurada" if settings.freesound_api_key
                                else "sem FREESOUND_API_KEY: só a biblioteca local")
    down = [name for name, st in [("Postgres", pg), ("Redis", rd), ("Orquestrador", orch), ("Workers", workers)]
            if not st.ok]
    if down:
        level, message = "red", f"Parado: {', '.join(down)}"
    elif not gemini.ok or not freesound.ok:
        level, message = "yellow", gemini.detail if not gemini.ok else freesound.detail
    else:
        level, message = "green", "Tudo rodando"
    return S.Health(level=level, message=message, postgres=pg, redis=rd, orchestrator=orch, workers=workers,
                    gemini=gemini, freesound=freesound, fake_models=fake)


def _sound_out(snd) -> S.SoundOut:
    return S.SoundOut(id=snd.id, kind=snd.kind, name=snd.name, description=snd.description, tags=snd.tags,
                      duration_s=snd.duration_s, url=f"/library/{snd.path}", license=snd.license,
                      author=snd.author, source_url=snd.url, needs_credit=snd.needs_credit, source=snd.source,
                      created_at=snd.created_at)


@router.get("/sounds", response_model=list[S.SoundOut])
def list_sounds(ids: str | None = None, kind: str | None = None, q: str | None = None):
    """A biblioteca de sons. `q` busca palavras no nome, na descrição e nas tags."""
    if ids:
        wanted = [int(i) for i in ids.split(",") if i.strip().isdigit()]
        return [_sound_out(snd) for snd in sounds.by_ids(wanted).values()]
    return [_sound_out(snd) for snd in sounds.catalog(kind, q or "", limit=500)]


MAX_UPLOAD = 200 * 1024 * 1024


@router.post("/sounds/upload", response_model=S.SoundOut, status_code=201)
async def upload_sound(request: Request, kind: Literal["sfx", "music"], name: str = Query(min_length=2),
                       filename: str = "audio", description: str = "", tags: str = "", license: str = "",
                       author: str = "", url: str = ""):
    """Importa um arquivo de áudio (o corpo da requisição é o próprio arquivo, sem multipart).

    Converte para FLAC 48 kHz com volume normalizado, como `studio sounds add`.
    """
    suffix = Path(filename).suffix.lower()[:8] or ".audio"
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / f"upload{suffix}"
        size = 0
        with src.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, "Arquivo grande demais (máximo 200 MB).")
                f.write(chunk)
        if not size:
            raise HTTPException(422, "O arquivo veio vazio.")
        try:
            snd = await run_in_threadpool(
                sounds.import_file, src, kind, name.strip(), description.strip(),
                [t.strip() for t in tags.split(",") if t.strip()], license.strip(), author.strip(), url.strip())
        except RuntimeError as e:      # ffmpeg não leu o arquivo
            raise HTTPException(422, f"Não consegui ler esse áudio: {str(e)[-300:]}") from e
    return _sound_out(snd)


@router.post("/sounds/freesound", response_model=list[S.SoundOut])
def fetch_freesound(body: S.FreesoundFetch):
    """Busca no Freesound (só licenças livres) e importa os melhores resultados."""
    if not sounds.freesound_enabled():
        raise HTTPException(409, "Defina FREESOUND_API_KEY no .env (é grátis: https://freesound.org/apiv2/apply).")
    try:
        found = sounds.freesound_fetch(body.query, body.kind, body.limit)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"O Freesound não respondeu: {e}") from e
    return [_sound_out(snd) for snd in found]
