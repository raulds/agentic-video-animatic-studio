"""Tempo real: Server-Sent Events lendo o Redis Stream de eventos do estúdio.

Sem consumer group: cada conexão lê o stream do ponto em que parou (Last-Event-ID) ou só o que
chegar depois de conectar. Um comentário a cada 15 s mantém a conexão viva.
"""

import json

import redis.asyncio as aioredis
from fastapi import APIRouter, Header, Request
from fastapi.responses import StreamingResponse

from studio.api import views
from studio.config import settings
from studio.db import session
from studio.events import Event

router = APIRouter(tags=["tempo real"])

BLOCK_MS = 15_000


def _format(stream_id: str, event: Event) -> str:
    data = {"stream_id": stream_id, **event.model_dump(mode="json")}
    return f"id: {stream_id}\nevent: studio\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/events/stream", response_class=StreamingResponse,
            responses={200: {"content": {"text/event-stream": {}}, "description": "Eventos do estúdio"}})
async def stream(request: Request, story: str | None = None, since: str | None = None,
                 last_event_id: str | None = Header(None)):
    """`story` filtra por história (id inteiro ou os 8 primeiros caracteres). `since`/Last-Event-ID retoma."""
    story_id = None
    if story:
        with session() as s:
            story_id = str(views.find_story(s, story).id)
    start = last_event_id or since or "$"

    async def generate():
        # socket_timeout maior que o BLOCK do XREAD; senão o próprio bloqueio vira timeout
        r = aioredis.from_url(settings.redis_url, decode_responses=True, socket_timeout=BLOCK_MS / 1000 + 15)
        last = start
        try:
            if last == "$":     # "$" só vale na primeira leitura: guarda o id real do topo do stream
                top = await r.xrevrange(settings.events_stream, count=1)
                last = top[0][0] if top else "0-0"
            yield "retry: 3000\n\n"
            while not await request.is_disconnected():
                resp = await r.xread({settings.events_stream: last}, block=BLOCK_MS, count=100)
                if not resp:
                    yield ": ping\n\n"
                    continue
                for _, entries in resp:
                    for stream_id, fields in entries:
                        last = stream_id
                        event = Event.from_fields(fields)
                        if story_id is None or event.story_id == story_id:
                            yield _format(stream_id, event)
        finally:
            await r.aclose()

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
