"""Histórias paradas: tempo esgotado sem deixar job fantasma, varredura de jobs perdidos e TTS que desanda."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from dramatiq.middleware.time_limit import TimeLimitExceeded
from sqlalchemy import select

from studio import tasks, worker_status
from studio.db import session
from studio.db.models import Job, Story
from studio.pipeline import orchestrator, work
from studio.providers import tts


@pytest.fixture
def story_id(client_id):
    with session() as s:
        story = Story(client_id=client_id, title="Teste", briefing={"idea": "x"}, options={}, stage="script",
                      status="running")
        s.add(story)
        s.flush()
        sid = story.id
    yield sid
    with session() as s:          # sem deixar jobs na fila para os outros testes
        s.delete(s.get(Story, sid))


def _job(story_id, key="audio:2.1", actor="audio_task", status="running", minutes_ago=0, attempts=1) -> str:
    with session() as s:
        job = Job(story_id=story_id, key=key, actor=actor, status=status, attempts=attempts,
                  started_at=datetime.now(UTC) - timedelta(minutes=minutes_ago))
        s.add(job)
        s.flush()
        return str(job.id)


def _reap(story_id):
    """Só o que é desta história (o banco dos testes guarda jobs de outras)."""
    return [r for r in orchestrator.reap_stale_jobs() if r[0] == story_id]


def _status(job_id):
    with session() as s:
        job = s.get(Job, job_id)
        return job.status, job.error


@pytest.fixture
def message(monkeypatch):
    msg = SimpleNamespace(options={"retries": 0}, actor_name="audio_task")
    monkeypatch.setattr(tasks.CurrentMessage, "get_current_message", staticmethod(lambda: msg))
    return msg


def test_time_limit_is_recorded_and_the_last_one_fails_the_job(story_id, message, monkeypatch):
    def slow(*_):
        raise TimeLimitExceeded()

    monkeypatch.setattr(work, "execute", slow)
    job_id = _job(story_id, status="queued", attempts=0)
    with pytest.raises(TimeLimitExceeded):          # ainda tem tentativas: o Dramatiq tenta de novo
        tasks.run_job(job_id)
    assert _status(job_id) == ("running", "Tempo esgotado: a tentativa passou de 4 min")

    message.options["retries"] = tasks.MAX_RETRIES  # última tentativa: vira falha, não fantasma
    tasks.run_job(job_id)
    assert _status(job_id)[0] == "failed"


def test_lost_job_gets_a_new_try_then_fails(story_id, monkeypatch):
    monkeypatch.setattr(worker_status, "read_all", lambda: [])
    recent = _job(story_id, key="audio:1.1", minutes_ago=2)
    lost = _job(story_id, key="audio:2.1", minutes_ago=30)
    assert _reap(story_id) == [(story_id, "audio:2.1", "retry")]
    assert _status(recent)[0] == "running"
    status, error = _status(lost)
    assert status == "abandoned" and error.startswith(orchestrator.STALE_MARK)

    again = _job(story_id, key="audio:2.1", minutes_ago=30)        # travou de novo: para e avisa
    assert _reap(story_id) == [(story_id, "audio:2.1", "failed")]
    assert _status(again)[0] == "failed"


def test_job_a_worker_is_running_is_left_alone(story_id, monkeypatch):
    slow = _job(story_id, key="agent:script", actor="agent_task", minutes_ago=50)
    monkeypatch.setattr(worker_status, "read_all", lambda: [{"current": [{"args": [slow]}]}])
    assert _reap(story_id) == []
    assert _status(slow)[0] == "running"


def test_lost_job_is_recreated(story_id, monkeypatch):
    monkeypatch.setattr(worker_status, "read_all", lambda: [])
    sent = []
    monkeypatch.setattr(orchestrator, "missing_work", lambda s, story: ["agent:script"])
    monkeypatch.setattr(tasks.agent_task, "send", lambda job_id: sent.append(job_id))
    _job(story_id, key="agent:script", actor="agent_task", minutes_ago=40)
    _reap(story_id)                       # o que a varredura faz, só com esta história
    orchestrator.advance(story_id)
    with session() as s:
        active = s.scalars(select(Job).where(Job.story_id == story_id, Job.status == "queued")).all()
    assert [j.key for j in active] == ["agent:script"] and sent == [str(active[0].id)]


def test_tts_runaway_is_retried(monkeypatch):
    def interaction(status, data=b"UklGRg=="):
        return SimpleNamespace(status=status, output_audio=SimpleNamespace(data=data))

    calls = []

    class FakeClient:
        class interactions:
            @staticmethod
            def create(**kw):
                calls.append(kw)
                return interaction(calls[-1].get("_status", "requires_continuation"))

    monkeypatch.setattr(tts.settings, "studio_fake_models", False)
    monkeypatch.setattr(tts, "_client", lambda: FakeClient)
    with pytest.raises(tts.TTSIncomplete):
        tts.synthesize("Olá", "Kore")
    assert calls[0]["automatic_continuation"] is False and calls[0]["timeout"] == tts.CALL_TIMEOUT_S
    assert tasks.retriable(tts.TTSIncomplete("x"))


def test_max_line_seconds():
    assert work.max_line_seconds("Oi.") == 15
    assert work.max_line_seconds(" ".join(["palavra"] * 40)) == 53
