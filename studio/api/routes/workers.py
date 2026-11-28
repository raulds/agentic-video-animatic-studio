"""Página Workers: processos vivos, o que cada thread está fazendo, filas, jobs e falhas recentes.

Junta três fontes: o estado que cada worker publica (`studio.worker_status`), as chaves do RedisBroker
do Dramatiq (filas, mensagens pegas, mortas) e a tabela `job` do Postgres (a visão do orquestrador).
"""

import time
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from sqlalchemy import func, select

from studio import events, supervisor, worker_status
from studio.api import schemas as S
from studio.api.views import NotFound, short
from studio.db import session
from studio.db.models import Job, Series, Story

router = APIRouter(prefix="/workers", tags=["workers"])

NS = "dramatiq"
HEARTBEATS = f"{NS}:__heartbeats__"
ALIVE_S = 60          # sinal de vida do Dramatiq
STATUS_ALIVE_S = 15   # o estado detalhado é publicado a cada 5 s
ORPHAN_AFTER_S = 15   # um job que acabou de começar pode ainda não estar no último estado publicado
QUEUES = {"agents": "Agentes (texto)", "media.image": "Imagens", "media.audio": "Vozes",
          "render": "Edição e render", "series": "Roteirista da Série"}
ACTOR_QUEUE = {"agent_task": "agents", "image_task": "media.image", "audio_task": "media.audio",
               "render_task": "render", "series_task": "series"}
AGENTS = {"concept": "Conceito", "script": "Roteiro", "casting": "Escalação das vozes", "art": "Direção de arte",
          "storyboard": "Storyboard"}
KINDS = {"agent": "Agentes", "image": "Imagens", "review": "Revisor", "audio": "Vozes", "sound": "Sons",
         "edit": "Edição", "render": "Render"}


def job_label(key: str) -> str:
    """'image:shot:3' → 'Imagem do shot 3'."""
    kind, _, rest = key.partition(":")
    sub, _, name = rest.partition(":")
    match kind:
        case "agent":
            return AGENTS.get(rest, rest)
        case "image":
            return f"Ficha de {name}" if sub == "ref" else f"Imagem do shot {name}"
        case "review":
            return f"Revisor no shot {name}"
        case "audio":
            return f"Voz da fala {name}"
        case "sound":
            return "Busca de sons" if rest == "fetch" else "Sonoplastia"
        case "edit":
            return "Edição"
        case "render":
            return "Render do vídeo"
    return key


def _ts(value: float) -> datetime:
    return datetime.fromtimestamp(value, UTC)


def _queues(r) -> list[S.QueueOut]:
    """Contagens direto das chaves do RedisBroker (ver dramatiq/brokers/redis/dispatch.lua)."""
    fetched = dict.fromkeys(QUEUES, 0)
    for key in r.scan_iter(match=f"{NS}:__acks__.*", count=200):
        for name in QUEUES:      # $ns:__acks__.<worker>.<fila>[.DQ]
            if key.endswith(f".{name}") or key.endswith(f".{name}.DQ"):
                fetched[name] += r.scard(key)
    return [S.QueueOut(name=name, label=label, waiting=r.llen(f"{NS}:{name}"), retrying=r.llen(f"{NS}:{name}.DQ"),
                       fetched=fetched[name], dead=r.zcard(f"{NS}:{name}.XQ"))
            for name, label in QUEUES.items()]


def _task(t: dict, jobs: dict[str, Job], titles: dict, series: dict[str, Series]) -> S.WorkerTask:
    """Uma thread ocupada: o argumento da mensagem é o id do job (ou da série, no Roteirista da Série)."""
    arg = t["args"][0] if t["args"] else ""
    label, story_id, title, series_id = t["actor"], None, None, None
    if t["actor"] == "series_task":
        kind = t["args"][2] if len(t["args"]) > 2 else "bible"
        label = "Proposta de ajuste do arco" if kind == "proposal" else "Bíblia da série"
        if se := series.get(arg):
            series_id, title = short(se.id), se.title or se.briefing.get("idea", "")[:60]
    elif job := jobs.get(arg):
        label, story_id, title = job_label(job.key), short(job.story_id), titles.get(job.story_id)
    return S.WorkerTask(thread=t["thread"], actor=t["actor"], queue=t["queue"], started_at=_ts(t["started_at"]),
                        retries=t.get("retries", 0), label=label, story_short_id=story_id, story_title=title,
                        series_short_id=series_id)


def _processes(r, states: list[dict], jobs: dict, titles: dict, series: dict,
               supervisors: set[str]) -> list[S.WorkerProcess]:
    now = time.time()
    out = [S.WorkerProcess(
        id=w["id"], host=w["host"], pid=w["pid"], threads=w["threads"], queues=w["queues"],
        started_at=_ts(w["started_at"]), seen_at=_ts(w["seen_at"]), alive=now - w["seen_at"] < STATUS_ALIVE_S,
        detailed=True, processed=w["processed"], failed=w["failed"],
        current=[_task(t, jobs, titles, series) for t in w["current"]],
        supervisor=w.get("supervisor"), restartable=w.get("supervisor") in supervisors) for w in states]
    if not out:      # workers de antes desta página: só o sinal de vida do Dramatiq
        for worker, ms in r.zrangebyscore(HEARTBEATS, (now - ALIVE_S) * 1000, "+inf", withscores=True):
            out.append(S.WorkerProcess(id=worker[:8], host="", pid=None, threads=None, queues=[], started_at=None,
                                       seen_at=_ts(ms / 1000), alive=True, detailed=False, processed=None,
                                       failed=None, current=[]))
    return out


def _job_out(job: Job, titles: dict, executing: set[str] | None) -> S.JobOut:
    """`executing` = ids de job nas threads agora (None: os workers não publicam o estado)."""
    state = job.status
    if job.status == "running":
        recent = job.started_at and (datetime.now(UTC) - job.started_at).total_seconds() < ORPHAN_AFTER_S
        if executing is not None and str(job.id) in executing:
            state = "executing"
        elif job.error:
            state = "retrying"      # a última tentativa falhou; o Dramatiq tenta de novo depois de esperar
        else:
            state = "executing" if executing is None or recent else "orphan"
    return S.JobOut(id=job.id, key=job.key, label=job_label(job.key), kind=job.key.split(":")[0],
                    queue=ACTOR_QUEUE.get(job.actor, job.actor), status=job.status, state=state,
                    attempts=job.attempts, error=job.error, story_short_id=short(job.story_id),
                    story_title=titles.get(job.story_id, ""), created_at=job.created_at, started_at=job.started_at,
                    finished_at=job.finished_at)


def _last_hour(s, now: datetime) -> list[S.KindStats]:
    kind = func.split_part(Job.key, ":", 1)
    rows = s.execute(select(kind, Job.status, func.count(),
                            func.avg(func.extract("epoch", Job.finished_at - Job.started_at)))
                     .where(Job.finished_at > now - timedelta(hours=1), Job.status.in_(("done", "failed")))
                     .group_by(kind, Job.status)).all()
    stats: dict[str, dict] = {}
    for kind, status, count, avg in rows:
        st = stats.setdefault(kind, {"done": 0, "failed": 0, "avg_s": None})
        st[status] = count
        if status == "done" and avg is not None:
            st["avg_s"] = round(float(avg), 1)
    return [S.KindStats(kind=k, label=KINDS.get(k, k), **v) for k, v in sorted(stats.items())]


def _supervisor_out(sup: dict) -> S.SupervisorOut:
    last = sup.get("last_restart") or {}
    return S.SupervisorOut(id=sup["id"], host=sup["host"], pid=sup["pid"], worker_pid=sup.get("worker_pid"),
                           started_at=_ts(sup["started_at"]),
                           worker_started_at=_ts(sup["worker_started_at"]) if sup.get("worker_started_at") else None,
                           restarts=sup.get("restarts", 0),
                           last_restart_at=_ts(last["at"]) if last.get("at") else None,
                           last_restart_reason=last.get("reason"))


NO_SUPERVISOR = ("Nenhum worker sob o supervisor: ele sobe com `uv run studio up` (ou `studio worker`). "
                 "Pare o worker atual (Ctrl+C; se travar, pkill -9 -f \"dramatiq studio.tasks\") e suba de novo.")


@router.post("/restart", response_model=S.RestartOut, status_code=202)
def restart_all():
    """Reinicia todos os workers supervisionados. O que estava rodando volta para a fila e recomeça."""
    sups = supervisor.read_all()
    if not sups:
        raise ValueError(NO_SUPERVISOR)
    for sup in sups:
        supervisor.request_restart(sup["id"], "pedido pela página Workers")
    return S.RestartOut(message="Reiniciando os workers. O que estava rodando volta para a fila e recomeça.")


@router.post("/{worker_id}/restart", response_model=S.RestartOut, status_code=202)
def restart(worker_id: str):
    """Reinicia um worker (mata o processo, inclusive um ffmpeg travado, e sobe outro). As tarefas que
    ele estava fazendo voltam para a fila na hora e recomeçam do zero."""
    state = next((w for w in worker_status.read_all() if w["id"] == worker_id), None)
    if state is None:
        raise NotFound("Este worker não está mais publicando o estado (já parou ou reiniciou).")
    sid = state.get("supervisor")
    if not sid:
        raise ValueError(NO_SUPERVISOR)
    try:
        supervisor.request_restart(sid, "pedido pela página Workers")
    except LookupError as e:
        raise ValueError(f"{e} {NO_SUPERVISOR}") from e
    n = len(state.get("current", []))
    return S.RestartOut(message=f"Reiniciando o worker. {n} tarefa(s) voltam para a fila e recomeçam."
                        if n else "Reiniciando o worker.")


@router.get("", response_model=S.WorkersOverview)
def overview():
    r = events._redis()
    now = datetime.now(UTC)
    states = worker_status.read_all()
    sups = supervisor.read_all()
    executing = {t["args"][0] for w in states for t in w["current"] if t["args"]} if states else None
    with session() as s:
        active = list(s.scalars(select(Job).where(Job.status.in_(("queued", "running"))).order_by(Job.created_at)))
        failed = list(s.scalars(select(Job).where(Job.status == "failed", Job.finished_at > now - timedelta(days=1))
                                .order_by(Job.finished_at.desc()).limit(50)))
        titles = {st.id: st.title or st.briefing.get("idea", "")[:60] for st in s.scalars(
            select(Story).where(Story.id.in_({j.story_id for j in [*active, *failed]})))}
        writing = list(s.scalars(select(Series).where(Series.bible_status == "writing")))
        jobs = {str(j.id): j for j in active}
        series = {str(se.id): se for se in writing}
        return S.WorkersOverview(
            orchestrator=(S.ServiceStatus(ok=True, detail="ouvindo os eventos") if events.alive("orchestrator")
                          else S.ServiceStatus(ok=False, detail="parado: rode uv run studio up --web")),
            processes=_processes(r, states, jobs, titles, series, {sup["id"] for sup in sups}),
            supervisors=[_supervisor_out(sup) for sup in sups],
            queues=_queues(r),
            running=[_job_out(j, titles, executing) for j in active if j.status == "running"],
            queued=[_job_out(j, titles, executing) for j in active if j.status == "queued"],
            failed=[_job_out(j, titles, executing) for j in failed],
            last_hour=_last_hour(s, now),
            series_writing=[S.SeriesWork(short_id=short(se.id), title=se.title or se.briefing.get("idea", "")[:60],
                                         kind=(se.bible_job or {}).get("kind", "bible")) for se in writing],
            generated_at=now)
