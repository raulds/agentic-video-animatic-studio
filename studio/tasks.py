"""Actors Dramatiq: executam os jobs criados pelo orquestrador.

Filas: agents (LLM), media.image, media.audio, render. Cada actor recebe só o id do job; o job
diz o que fazer (chave) e o resultado vai para o banco. No fim, um evento avisa o orquestrador.
"""

import logging
from datetime import UTC, datetime

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.middleware import CurrentMessage
from dramatiq.middleware.time_limit import TimeLimitExceeded
from google.genai import errors as genai_errors
from pydantic_ai.exceptions import ModelHTTPError

from studio import events, observability
from studio.config import settings
from studio.db import session
from studio.db.models import Job
from studio.pipeline import work
from studio.pipeline.orchestrator import TIME_LIMIT_S
from studio.providers.image import ImageQuotaError
from studio.worker_status import WorkerStatus

log = logging.getLogger("studio.tasks")

observability.setup("worker")

broker = RedisBroker(url=settings.redis_url)
broker.add_middleware(CurrentMessage())
broker.add_middleware(WorkerStatus())      # o que cada thread está fazendo, para a página Workers
dramatiq.set_broker(broker)

MAX_RETRIES = settings.max_job_attempts - 1


def retriable(e: BaseException) -> bool:
    """Erros temporários (429, 5xx, timeout, tempo do job esgotado) valem nova tentativa; erro de
    configuração/cota, não."""
    if isinstance(e, TimeLimitExceeded):
        return True
    if isinstance(e, ImageQuotaError):
        return False
    if isinstance(e, genai_errors.ClientError):
        return e.code == 429
    if isinstance(e, ModelHTTPError):
        return e.status_code == 429 or e.status_code >= 500
    return not isinstance(e, (ValueError, KeyError, LookupError, AssertionError))


def event_type(key: str, phase: str) -> tuple[str, str]:
    """Chave do job → (tipo de evento, entidade). Ex.: image:shot:7 → shot.image.completed."""
    kind, _, rest = key.partition(":")
    match kind:
        case "agent":
            return f"{rest}.generation.{phase}", rest
        case "image":
            sub, _, name = rest.partition(":")
            return (f"{'character.reference' if sub == 'ref' else 'shot.image'}.{phase}", f"{sub}:{name}")
        case "audio":
            return f"line.audio.{phase}", rest
        case "review":
            return f"shot.review.{phase}", rest
        case "sound":
            return f"sound.{rest}.{phase}", "sound"
        case "edit":
            return f"timeline.edit.{phase}", "timeline"
        case _:
            return f"video.render.{phase}", "video"


def run_job(job_id: str) -> None:
    with session() as s:
        job = s.get(Job, job_id)
        if job is None or job.status not in ("queued", "running"):
            return     # já concluído/cancelado: mensagem repetida é ignorada (idempotência)
        job.status, job.attempts, job.started_at = "running", job.attempts + 1, datetime.now(UTC)
        story_id, key, attempt = job.story_id, job.key, job.attempts
    type_, entity = event_type(key, "started")
    events.publish(type_, story_id, entity_id=entity, attempt=attempt)

    try:
        result = work.execute(story_id, key)
    except (Exception, TimeLimitExceeded) as e:
        # TimeLimitExceeded herda de BaseException: sem pegá-lo aqui, o job ficava "running" para
        # sempre depois da última tentativa e a história parava esperando por ele.
        retries = CurrentMessage.get_current_message().options.get("retries", 0)
        final = not retriable(e) or retries >= MAX_RETRIES
        log.warning("job %s falhou (tentativa %s, final=%s): %r", key, attempt, final, e)
        if isinstance(e, TimeLimitExceeded):
            limit = TIME_LIMIT_S.get(CurrentMessage.get_current_message().actor_name, 0) // 60
            error = f"Tempo esgotado: a tentativa passou de {limit} min"
        else:
            error = f"{type(e).__name__}: {e}"
        with session() as s:
            job = s.get(Job, job_id)
            job.error = error[:4000]
            if final:
                job.status, job.finished_at = "failed", datetime.now(UTC)
        if final:
            type_, entity = event_type(key, "failed")
            events.publish(type_, story_id, entity_id=entity, error=error[:500])
            return
        raise    # o Dramatiq tenta de novo com backoff

    with session() as s:
        job = s.get(Job, job_id)
        job.status, job.error, job.finished_at = "done", "", datetime.now(UTC)
    type_, entity = event_type(key, "completed")
    events.publish(type_, story_id, entity_id=entity, **result)


_common = dict(max_retries=MAX_RETRIES, min_backoff=5_000, max_backoff=120_000,
               retry_when=lambda retries, e: retries < MAX_RETRIES and retriable(e))


@dramatiq.actor(queue_name="agents", time_limit=TIME_LIMIT_S["agent_task"] * 1000, **_common)
def agent_task(job_id: str) -> None:
    run_job(job_id)


@dramatiq.actor(queue_name="media.image", time_limit=TIME_LIMIT_S["image_task"] * 1000, **_common)
def image_task(job_id: str) -> None:
    run_job(job_id)


@dramatiq.actor(queue_name="media.audio", time_limit=TIME_LIMIT_S["audio_task"] * 1000, **_common)
def audio_task(job_id: str) -> None:
    run_job(job_id)


@dramatiq.actor(queue_name="render", time_limit=TIME_LIMIT_S["render_task"] * 1000, **_common)
def render_task(job_id: str) -> None:
    run_job(job_id)


@dramatiq.actor(queue_name="series", time_limit=TIME_LIMIT_S["series_task"] * 1000, max_retries=0)
def series_task(series_id: str, feedback: str | None = None, kind: str = "bible") -> None:
    """Escreve ou revisa a bíblia de uma série, ou prepara uma proposta de ajuste do arco (`kind`).

    Pedido pela interface; a CLI escreve a bíblia na hora.
    """
    import uuid

    from studio.pipeline import development
    development.run_bible_job(uuid.UUID(series_id), feedback, kind)
