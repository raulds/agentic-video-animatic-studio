"""Entrevista → bíblia → capítulos, com o banco de teste e os modelos falsos."""

import pytest

from studio.db import session
from studio.db.models import Interview, Series
from studio.pipeline import development, orchestrator, repo
from studio.schemas.interview import StorySheet
from studio.schemas.series import SeriesBible
from tests.helpers import run_story


@pytest.fixture
def series_id(client_id):
    iid = development.start_interview(client_id, "Um residente que vive o que estudou", {"images": "placeholder"},
                                      StorySheet(kind="serie", chapters=3, duration_s=30))
    first = development.interview_turn(iid, "A ideia: Um residente que vive o que estudou")
    assert not first.ready and not first.sheet.missing()
    assert development.interview_turn(iid, "Pode escrever").ready
    sid, path = development.finish_interview(iid)
    assert path.endswith("biblia_v1.md")
    with session() as s:
        assert s.get(Interview, iid).status == "done"
    return sid


def test_chapter_needs_an_approved_bible(series_id):
    with pytest.raises(development.DevelopmentError, match="Aprove a bíblia"):
        development.start_chapter(series_id, 1)


def test_chapter_flow_with_setups_and_story_so_far(series_id):
    ch1 = development.approve_bible(series_id, start=True)
    story = run_story(ch1)
    assert (story.stage, story.status) == ("script", "awaiting_approval")
    with session() as s:
        script = repo.load(s, ch1, "script")
        bible = SeriesBible.model_validate(s.get(Series, series_id).bible)
    required = {(st.id, a) for a, items in bible.setups_for(1).items() for st in items}
    assert required <= {(u.setup_id, u.action) for u in script.setups}

    orchestrator.approve(ch1)
    ch2 = development.start_chapter(series_id, 2, force=True)      # sem esperar a arte do 1
    with session() as s:
        ctx = repo.context(s, ch2)
        assert ctx.previously.startswith("### Capítulo 1")
        assert repo.setup_status(s, series_id)


def test_revise_keeps_produced_chapters(series_id):
    ch1 = development.approve_bible(series_id, start=True)
    run_story(ch1)
    with session() as s:
        before = SeriesBible.model_validate(s.get(Series, series_id).bible).chapters[0]
    development.write_bible(series_id, "mude tudo")
    with session() as s:
        se = s.get(Series, series_id)
        assert se.bible_version == 2 and not se.approved
        assert SeriesBible.model_validate(se.bible).chapters[0] == before
    assert development.approve_bible(series_id, start=True) is None   # o capítulo 1 já existe
