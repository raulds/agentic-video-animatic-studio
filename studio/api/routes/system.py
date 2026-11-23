"""Painel, saúde do sistema, clientes e biblioteca de sons (leitura)."""

import time

from fastapi import APIRouter
from sqlalchemy import select, text

from studio import events
from studio.api import schemas as S
from studio.api import views
from studio.config import settings
from studio.db import session
from studio.db.models import Sound
from studio.schemas import ClientProfile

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


@router.get("/clients", response_model=list[S.ClientOut])
def clients():
    out = []
    for path in sorted(settings.clients_dir.glob("*.toml")):
        try:
            out.append(S.ClientOut(slug=path.stem, name=ClientProfile.load(path).name))
        except Exception:
            continue
    return out


@router.get("/sounds", response_model=list[S.SoundOut])
def sounds(ids: str | None = None, kind: str | None = None, q: str | None = None):
    stmt = select(Sound).order_by(Sound.kind, Sound.name).limit(500)
    if ids:
        stmt = stmt.where(Sound.id.in_([int(i) for i in ids.split(",") if i.strip().isdigit()]))
    if kind:
        stmt = stmt.where(Sound.kind == kind)
    if q:
        stmt = stmt.where(Sound.name.ilike(f"%{q}%") | Sound.description.ilike(f"%{q}%"))
    with session() as s:
        return [S.SoundOut(id=snd.id, kind=snd.kind, name=snd.name, description=snd.description,
                           tags=snd.tags, duration_s=snd.duration_s, url=f"/library/{snd.path}",
                           license=snd.license, author=snd.author, source_url=snd.url,
                           needs_credit=snd.needs_credit) for snd in s.scalars(stmt)]
