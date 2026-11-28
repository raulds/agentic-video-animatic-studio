"""Entrevistas: a conversa que abre toda história nova e termina numa bíblia para aprovar.

Cada mensagem é uma chamada ao Estrategista (alguns segundos, síncrona). Ao terminar, a série é
criada na hora e a bíblia é escrita em segundo plano (fila "series"); a interface acompanha pelos
eventos series.bible.*.
"""

import asyncio
import json
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from sqlalchemy import select

from studio.api import schemas as S
from studio.api import views
from studio.db import session
from studio.db.models import Interview, Series
from studio.pipeline import development
from studio.schemas.interview import StorySheet

router = APIRouter(prefix="/interviews", tags=["entrevistas"])
log = logging.getLogger(__name__)
_BACKGROUND: set[asyncio.Task] = set()
REVISED_SHEET = "A ficha mudou na entrevista: atualize a bíblia para refletir a ficha nova."


def _detail(interview_id) -> S.InterviewDetail:
    with session() as s:
        return views.interview_detail(s, s.get(Interview, interview_id))


def _id(ref: str):
    with session() as s:
        return views.find_interview(s, ref).id


def _turn(interview_id, text: str) -> S.TurnOut:
    try:
        turn = development.interview_turn(interview_id, text)
    except development.DevelopmentError:
        raise
    except Exception as e:      # rede/API: a conversa fica salva até a última rodada
        log.exception("entrevista %s", interview_id)
        raise HTTPException(502, f"Erro ao falar com o Estrategista: {e}. Tente de novo.") from e
    return S.TurnOut(message=turn.message, options=turn.options, ready=turn.ready, interview=_detail(interview_id))


@router.post("", response_model=S.InterviewDetail, status_code=201)
def create_interview(body: S.CreateInterview):
    """Cria a entrevista e já faz a primeira pergunta (se o Estrategista falhar, a página oferece começar)."""
    chapters = body.chapters if body.kind == "serie" else 1 if body.kind == "avulsa" else None
    prefill = StorySheet(kind=body.kind, chapters=chapters, duration_s=body.duration, notes=body.notes,
                         episode_mode=body.episode_mode)
    client_id = development.upsert_client(body.client)
    interview_id = development.start_interview(client_id, body.idea, {
        "format": body.format, "platform": body.platform, "notes": body.notes, "images": body.images,
        "review": body.review, "budget_brl": body.budget_brl, "exact_duration": body.exact_duration,
        "episode_mode": body.episode_mode}, prefill)
    try:
        development.interview_turn(interview_id, development.first_message(body.idea))
    except Exception:
        log.exception("primeira pergunta da entrevista %s", interview_id)
    return _detail(interview_id)


@router.get("", response_model=list[S.InterviewItem])
def list_interviews(status: Literal["open", "done"] | None = None):
    with session() as s:
        stmt = select(Interview).order_by(Interview.updated_at.desc())
        if status:
            stmt = stmt.where(Interview.status == status)
        return [views.interview_item(iv) for iv in s.scalars(stmt)]


@router.get("/{ref}", response_model=S.InterviewDetail)
def get_interview(ref: str):
    with session() as s:
        return views.interview_detail(s, views.find_interview(s, ref))


@router.post("/{ref}/messages", response_model=S.TurnOut)
def send_message(ref: str, body: S.Message):
    """Sua resposta (ou uma das opções clicáveis). O Estrategista atualiza a ficha e pergunta de novo."""
    return _turn(_id(ref), body.text.strip())


@router.post("/{ref}/start", response_model=S.TurnOut)
def start(ref: str):
    """Primeira pergunta, quando ela falhou na criação."""
    interview_id = _id(ref)
    with session() as s:
        idea = s.get(Interview, interview_id).idea
    return _turn(interview_id, development.first_message(idea))


def _input_text(interview_id, body: S.InterviewInput) -> str:
    if body.kind == "decide":
        return development.DECIDE_TEXT
    if body.kind == "start":
        with session() as s:
            return development.first_message(s.get(Interview, interview_id).idea)
    if not (body.text or "").strip():
        raise HTTPException(422, "Escreva a mensagem.")
    return body.text.strip()


@router.post("/{ref}/stream")
async def stream_turn(ref: str, body: S.InterviewInput):
    """Uma rodada com a mensagem do Estrategista chegando enquanto é escrita.

    Responde NDJSON, uma linha por evento: {"type": "delta", "text": <mensagem até agora>},
    {"type": "reset"} (o validador recusou e o modelo recomeçou), {"type": "done", "turn": TurnOut}
    ou {"type": "error", "detail": ...}.
    """
    interview_id = await run_in_threadpool(_id, ref)
    text = await run_in_threadpool(_input_text, interview_id, body)
    queue: asyncio.Queue = asyncio.Queue()

    async def on_message(message: str, restarted: bool) -> None:
        if restarted:
            await queue.put({"type": "reset"})
        await queue.put({"type": "delta", "text": message})

    async def work() -> None:
        try:
            turn = await development.interview_turn_stream(interview_id, text, on_message)
            detail = await run_in_threadpool(_detail, interview_id)
            out = S.TurnOut(message=turn.message, options=turn.options, ready=turn.ready, interview=detail)
            await queue.put({"type": "done", "turn": out.model_dump(mode="json")})
        except Exception as e:      # rede/API: a conversa fica salva até a última rodada
            log.exception("entrevista %s", interview_id)
            await queue.put({"type": "error", "detail": f"Erro ao falar com o Estrategista: {e}. Tente de novo."})

    async def lines():
        task = asyncio.create_task(work())
        try:
            while True:
                event = await queue.get()
                yield json.dumps(event, ensure_ascii=False) + "\n"
                if event["type"] in ("done", "error"):
                    break
        finally:
            if not task.done():      # o navegador fechou: a rodada termina e é salva mesmo assim
                _BACKGROUND.add(task)
                task.add_done_callback(_BACKGROUND.discard)

    return StreamingResponse(lines(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{ref}/decide", response_model=S.TurnOut)
def decide(ref: str):
    """"Decide você": o Estrategista escolhe a melhor opção para o ponto atual e segue."""
    return _turn(_id(ref), development.DECIDE_TEXT)


@router.patch("/{ref}/sheet", response_model=S.InterviewDetail)
def edit_sheet(ref: str, fields: dict[str, str | int | None]):
    """Edita campos da ficha à mão, sem conversar (valor vazio apaga)."""
    interview_id = _id(ref)
    development.update_sheet(interview_id, fields)
    return _detail(interview_id)


@router.post("/{ref}/reopen", response_model=S.InterviewDetail)
def reopen(ref: str):
    """Volta a uma entrevista terminada; ao terminar de novo, a bíblia da série é revisada."""
    interview_id = _id(ref)
    development.reopen_interview(interview_id)
    return _detail(interview_id)


@router.post("/{ref}/finish", response_model=S.Finished, status_code=202)
def finish(ref: str):
    """Fecha a entrevista, cria (ou atualiza) a série e pede a bíblia ao Roteirista da Série."""
    interview_id = _id(ref)
    with session() as s:
        iv = s.get(Interview, interview_id)
        revising = bool(iv.series_id and s.get(Series, iv.series_id).bible)
    series_id = development.close_interview(interview_id)
    development.request_bible(series_id, REVISED_SHEET if revising else None)
    return S.Finished(series_id=series_id, short_id=views.short(series_id))
