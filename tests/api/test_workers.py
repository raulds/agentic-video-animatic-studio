"""Página Workers: o estado publicado pelos workers e a visão juntando Redis e a tabela de jobs."""

import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from studio import events, worker_status
from studio.api.app import create_app
from studio.api.routes.workers import job_label
from studio.db import session
from studio.db.models import Job, Story
from studio.schemas import Briefing


@pytest.fixture(scope="module")
def api():
    return TestClient(create_app())


@pytest.fixture(autouse=True)
def clean_status():
    r = events._redis()
    for key in r.scan_iter(match=worker_status.PREFIX + "*"):
        r.delete(key)
    yield
    for key in r.scan_iter(match=worker_status.PREFIX + "*"):
        r.delete(key)


def _message(job_id: str, actor="image_task", queue="media.image", retries=0):
    return SimpleNamespace(actor_name=actor, queue_name=queue, args=(job_id,), options={"retries": retries})


def test_middleware_tracks_threads():
    mw = worker_status.WorkerStatus()
    mw.after_worker_boot(SimpleNamespace(get_declared_queues=lambda: {"agents", "render", "render.DQ"}),
                         SimpleNamespace(worker_threads=3, consumer_whitelist=None))
    mw.before_process_message(None, _message("abc"))
    snap = mw.snapshot()
    assert snap["threads"] == 3 and snap["queues"] == ["agents", "render"]
    assert [(t["thread"], t["actor"], t["args"]) for t in snap["current"]] == [(1, "image_task", ["abc"])]
    mw.after_process_message(None, _message("abc"), exception=RuntimeError("x"))
    snap = mw.snapshot()
    assert snap["current"] == [] and (snap["processed"], snap["failed"]) == (1, 1)
    assert worker_status.read_all()[0]["id"] == worker_status.worker_id()      # publicou na hora
    mw.before_worker_shutdown(None, None)
    assert worker_status.read_all() == []


def test_job_labels():
    assert [job_label(k) for k in ("agent:script", "image:shot:3", "image:ref:Ana", "audio:line:1.2",
                                   "review:shot:4", "sound:fetch", "sound:design", "edit:timeline", "render:video")] == [
        "Roteiro", "Imagem do shot 3", "Ficha de Ana", "Voz da fala 1.2", "Revisor no shot 4", "Busca de sons",
        "Sonoplastia", "Edição", "Render do vídeo"]


def test_overview(api, client_id):
    now = datetime.now(UTC)
    with session() as s:
        st = Story(client_id=client_id, briefing=Briefing(idea="Um teste de workers").model_dump(mode="json"),
                   options={}, stage="production", status="running", title="Teste de workers")
        s.add(st)
        s.flush()
        jobs = {
            "executing": Job(story_id=st.id, key="image:shot:1", actor="image_task", status="running", attempts=1,
                             started_at=now - timedelta(minutes=2)),
            "orphan": Job(story_id=st.id, key="image:shot:2", actor="image_task", status="running", attempts=1,
                          started_at=now - timedelta(minutes=5)),
            "recent": Job(story_id=st.id, key="image:shot:3", actor="image_task", status="running", attempts=1,
                          started_at=now - timedelta(seconds=2)),
            "retrying": Job(story_id=st.id, key="audio:line:1.1", actor="audio_task", status="running", attempts=2,
                            error="ModelHTTPError: 503", started_at=now - timedelta(minutes=1)),
            "queued": Job(story_id=st.id, key="review:shot:1", actor="agent_task", status="queued"),
            "failed": Job(story_id=st.id, key="agent:storyboard", actor="agent_task", status="failed", attempts=3,
                          error="boom", started_at=now - timedelta(minutes=3), finished_at=now - timedelta(minutes=2)),
            "done": Job(story_id=st.id, key="audio:line:1.2", actor="audio_task", status="done", attempts=1,
                        started_at=now - timedelta(seconds=40), finished_at=now - timedelta(seconds=30)),
        }
        s.add_all(jobs.values())
        s.flush()
        ids = {name: str(j.id) for name, j in jobs.items()}
    events._redis().set(worker_status.PREFIX + "maquina:42", json.dumps({
        "id": "maquina:42", "host": "maquina", "pid": 42, "threads": 2, "queues": ["agents", "media.image"],
        "started_at": time.time() - 600, "seen_at": time.time(), "processed": 10, "failed": 1,
        "current": [{"thread": 1, "actor": "image_task", "queue": "media.image", "args": [ids["executing"]],
                     "retries": 0, "started_at": time.time() - 120}]}), ex=30)

    data = api.get("/api/workers").json()
    proc = data["processes"][0]
    assert proc["alive"] and proc["detailed"] and proc["threads"] == 2
    task = proc["current"][0]
    assert task["label"] == "Imagem do shot 1" and task["story_title"] == "Teste de workers"
    states = {j["id"]: j["state"] for j in data["running"]}
    assert states[ids["executing"]] == "executing" and states[ids["orphan"]] == "orphan"
    assert states[ids["recent"]] == "executing" and states[ids["retrying"]] == "retrying"
    assert [j["id"] for j in data["queued"]] == [ids["queued"]]
    assert any(j["id"] == ids["failed"] and j["error"] == "boom" for j in data["failed"])
    audio = next(k for k in data["last_hour"] if k["kind"] == "audio")
    assert audio["done"] >= 1 and audio["avg_s"] is not None
    assert {q["name"] for q in data["queues"]} == {"agents", "media.image", "media.audio", "render", "series"}
