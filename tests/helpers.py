"""Roda a produção de uma história de forma síncrona, sem workers: advance → executa os jobs → repete."""

from datetime import UTC, datetime

from sqlalchemy import select

from studio.db import session
from studio.db.models import Job, Story
from studio.pipeline import orchestrator, work


def run_story(story_id, max_rounds: int = 60) -> Story:
    """Executa até a história parar (aprovação, falha ou pronto)."""
    for _ in range(max_rounds):
        orchestrator.advance(story_id)
        with session() as s:
            jobs = s.scalars(select(Job).where(Job.story_id == story_id, Job.status == "queued")).all()
            pending = [(j.id, j.key) for j in jobs]
        if not pending:
            break
        for job_id, key in pending:
            work.execute(story_id, key)
            with session() as s:
                job = s.get(Job, job_id)
                job.status, job.attempts, job.finished_at = "done", 1, datetime.now(UTC)
    with session() as s:
        return s.get(Story, story_id)
