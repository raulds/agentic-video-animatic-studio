"""Eventos do estúdio via Redis Streams.

Um stream (`studio.events`) e vários consumer groups. Cada grupo recebe todos os eventos e
confirma cada um com XACK. Mensagens que ficam sem XACK (consumidor caiu no meio) são
reivindicadas com XAUTOCLAIM; depois de MAX_DELIVERIES tentativas, vão para a dead letter.
"""

import json
import logging
import os
import socket
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from functools import cache

import redis
from pydantic import BaseModel, Field

from studio.config import settings

log = logging.getLogger("studio.events")

MAXLEN = 100_000
MAX_DELIVERIES = 5
CLAIM_IDLE_MS = 60_000


class Event(BaseModel):
    """Convenção de tipo: <entidade>.<ação>.<started|completed|failed>, mais story.stage.changed etc."""

    id: str = Field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:20]}")
    type: str
    story_id: str = ""
    entity_id: str = ""
    payload: dict = {}
    ts: datetime = Field(default_factory=lambda: datetime.now(UTC))

    def to_fields(self) -> dict[str, str]:
        return {"id": self.id, "type": self.type, "story_id": self.story_id,
                "entity_id": self.entity_id, "payload": json.dumps(self.payload, ensure_ascii=False),
                "ts": self.ts.isoformat()}

    @classmethod
    def from_fields(cls, fields: dict[str, str]) -> "Event":
        return cls(**{**fields, "payload": json.loads(fields.get("payload") or "{}")})


@cache
def _redis() -> redis.Redis:
    # socket_timeout maior que o BLOCK do XREADGROUP; senão o próprio bloqueio vira timeout
    return redis.Redis.from_url(settings.redis_url, decode_responses=True, socket_timeout=30,
                                health_check_interval=30)


def publish(type: str, story_id: str = "", entity_id: str = "", **payload) -> Event:
    event = Event(type=type, story_id=str(story_id), entity_id=entity_id, payload=payload)
    _redis().xadd(settings.events_stream, event.to_fields(), maxlen=MAXLEN, approximate=True)
    return event


def consume(group: str, handler: Callable[[Event], None], stop: Callable[[], bool] = lambda: False,
            block_ms: int = 5000, on_idle: Callable[[], None] | None = None) -> None:
    """Loop de um consumidor do grupo. O handler precisa ser idempotente (entrega at-least-once)."""
    r, stream = _redis(), settings.events_stream
    consumer = f"{socket.gethostname()}-{os.getpid()}"
    try:
        r.xgroup_create(stream, group, id="$", mkstream=True)
    except redis.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise

    def handle(msg_id: str, fields: dict) -> None:
        try:
            handler(Event.from_fields(fields))
            r.xack(stream, group, msg_id)
        except Exception:
            log.exception("[%s] falha no evento %s (%s); será reentregue", group, msg_id, fields.get("type"))

    last_claim = 0.0
    while not stop():
        try:
            last_claim = _poll(r, stream, group, consumer, handle, last_claim, block_ms, on_idle)
        except (redis.ConnectionError, redis.TimeoutError) as e:
            log.warning("[%s] Redis indisponível (%s); tentando de novo em 2s", group, e)
            time.sleep(2)


def _poll(r, stream, group, consumer, handle, last_claim, block_ms, on_idle) -> float:
    """Uma rodada: reivindica pendentes abandonados e lê eventos novos."""
    # 1) pendentes abandonados por outro consumidor (ou por este, antes de cair)
    if time.monotonic() - last_claim > CLAIM_IDLE_MS / 1000:
        last_claim = time.monotonic()
        _, claimed, _ = r.xautoclaim(stream, group, consumer, min_idle_time=CLAIM_IDLE_MS, count=50)
        for msg_id, fields in claimed:
            if _delivery_count(r, stream, group, msg_id) > MAX_DELIVERIES:
                r.xadd(f"{stream}.dlq", {**fields, "group": group, "original_id": msg_id})
                r.xack(stream, group, msg_id)
                log.error("[%s] evento %s foi para a dead letter", group, msg_id)
            else:
                handle(msg_id, fields)
    # 2) eventos novos
    resp = r.xreadgroup(group, consumer, {stream: ">"}, count=50, block=block_ms)
    if not resp and on_idle:
        on_idle()
    for _, entries in resp or []:
        for msg_id, fields in entries:
            handle(msg_id, fields)
    return last_claim


def _delivery_count(r: redis.Redis, stream: str, group: str, msg_id: str) -> int:
    info = r.xpending_range(stream, group, min=msg_id, max=msg_id, count=1)
    return info[0]["times_delivered"] if info else 0


HEARTBEAT_TTL_S = 60


def heartbeat(name: str) -> None:
    """Sinal de vida de um processo (ex.: o orquestrador), lido pelo /api/system/health."""
    _redis().set(f"studio:heartbeat:{name}", datetime.now(UTC).isoformat(), ex=HEARTBEAT_TTL_S)


def alive(name: str) -> bool:
    return bool(_redis().exists(f"studio:heartbeat:{name}"))


def tail(story_id: str | None = None, since: str = "$", block_ms: int = 5000):
    """Lê o stream sem consumer group (para acompanhar ao vivo na CLI). Gera eventos."""
    r, stream, last = _redis(), settings.events_stream, since
    while True:
        for _, entries in r.xread({stream: last}, block=block_ms, count=100) or []:
            for msg_id, fields in entries:
                last = msg_id
                event = Event.from_fields(fields)
                if story_id is None or event.story_id == story_id:
                    yield event
