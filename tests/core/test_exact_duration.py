"""Duração exata: o roteiro mira o alvo, a revisão automática pede mais ou menos fala e a edição fecha
o vídeo no alvo, ao quadro, só mexendo nos respiros."""

import pytest
from sqlalchemy import select

from studio import storage
from studio.agents.screenwriter import duration_problem
from studio.db import session
from studio.db.models import Artifact, Story
from studio.pipeline import development, orchestrator, repo
from studio.pipeline.fit import FPS, fit_timeline
from studio.render.ffmpeg import probe_duration
from studio.schemas import Briefing
from studio.schemas.storyboard import CameraMove
from studio.schemas.timeline import Timeline, TimelineClip
from tests.helpers import run_story


def _clip(seconds: float, transition: str = "cut") -> TimelineClip:
    return TimelineClip(shot_number=1, image_path="x.png", duration_s=seconds,
                        camera=CameraMove(type="static"), transition_in=transition)


def _total(clips) -> float:
    return Timeline(width=1080, height=1920, clips=clips).total_duration()


# ------------------------------------------------------------------ a edição

def test_fit_pads_to_the_frame():
    clips = [_clip(5.0), _clip(4.0, "fade"), _clip(2.0, "fade"), _clip(6.0)]
    ends = [4.2, 3.3, None, 5.1]
    result = fit_timeline(clips, ends, 19.0)
    assert result.missing_s == 0 and result.change_s > 0
    assert round(_total(clips) * FPS) == 19 * FPS
    assert all(round(c.duration_s * FPS) == c.duration_s * FPS for c in clips)     # quadros inteiros
    assert clips[-1].duration_s - 6.0 >= clips[2].duration_s - 2.0                 # o último segura mais


def test_fit_shrinks_without_cutting_speech():
    clips = [_clip(5.0), _clip(4.0, "fade"), _clip(3.0)]
    ends = [4.2, 3.3, None]
    result = fit_timeline(clips, ends, 10.5)
    assert result.missing_s == 0 and result.change_s < 0
    assert clips[0].duration_s >= 4.2 + 0.25 and clips[1].duration_s >= 3.3 + 0.25
    assert round(_total(clips) * FPS) == round(10.5 * FPS)


def test_fit_reports_what_does_not_fit():
    clips = [_clip(5.0), _clip(5.0)]
    assert fit_timeline(clips, [4.0, 4.0], 30.0).missing_s > 0          # curto demais para só pausas
    clips = [_clip(5.0), _clip(5.0)]
    assert fit_timeline(clips, [4.8, 4.8], 8.0).missing_s < 0           # a fala não cabe


# ------------------------------------------------------------------ o roteiro

def test_script_window():
    exact = Briefing(idea="x", target_duration_s=179, exact_duration=True)
    assert duration_problem(exact, 168) == ""
    assert "acrescente cerca de" in duration_problem(exact, 140)
    assert "tire cerca de" in duration_problem(exact, 190)
    assert duration_problem(Briefing(idea="x", target_duration_s=179), 140) == ""   # sem exata: ±35%


# ------------------------------------------------------------------ do roteiro ao vídeo

def _story(client_id, seconds: int, exact: bool) -> Story:
    with session() as s:
        st = Story(client_id=client_id, briefing=Briefing(idea="Uma médica que vê acontecer o que estudou",
                                                          target_duration_s=seconds,
                                                          exact_duration=exact).model_dump(mode="json"),
                   options={"images": "placeholder", "review": False}, stage="concept", status="running")
        s.add(st)
        s.flush()
        return st.id


def _to(story_id, stage: str):
    story = run_story(story_id)
    while story.stage != stage:
        assert story.status == "awaiting_approval", (story.stage, story.status, story.status_reason)
        orchestrator.approve(story_id)
        story = run_story(story_id)
    return story


def _video_seconds(story_id) -> float:
    with session() as s:
        return probe_duration(storage.absolute(repo.current_asset(s, story_id, "video").path))


def test_exact_video(client_id):
    sid = _story(client_id, 40, exact=True)
    _to(sid, "rendering")
    with session() as s:
        tl = repo.load(s, sid, "timeline")
    assert tl.total_duration() == pytest.approx(40.0, abs=1e-6) and tl.fit_s > 0 and tl.fit_missing_s == 0
    assert _video_seconds(sid) == pytest.approx(40.0, abs=0.05)


def test_short_speech_asks_for_more(client_id, monkeypatch):
    """Com as vozes gravadas curtas demais, o roteiro volta pedindo mais fala (o modelo falso não obedece,
    então desiste depois de 2 revisões automáticas e espera você no roteiro)."""
    monkeypatch.setattr(orchestrator, "estimated_video_s", lambda speech, n: 20.0)
    sid = _story(client_id, 40, exact=True)
    story = run_story(sid)
    assert story.stage == "script" and story.status == "awaiting_approval"
    with session() as s:
        feedbacks = s.scalars(select(Artifact.feedback).where(Artifact.story_id == sid, Artifact.kind == "script")
                              .order_by(Artifact.version)).all()
    assert len(feedbacks) == 3 and all("Desenvolva cerca de" in f for f in feedbacks[1:])


def test_reopen_with_new_duration(client_id):
    sid = _story(client_id, 30, exact=False)
    _to(sid, "rendering")
    orchestrator.approve(sid)
    with session() as s:
        assert s.get(Story, sid).status == "done"
        concept, style = (repo.current_artifact(s, sid, k).version for k in ("concept", "style_bible"))
    with pytest.raises(ValueError, match="o que mudar"):
        orchestrator.reopen_script(sid, "")
    orchestrator.reopen_script(sid, "Desenvolva o caso para a nova duração.", 60, True)
    story = run_story(sid)
    assert (story.stage, story.status) == ("script", "awaiting_approval")
    with session() as s:
        assert repo.current_artifact(s, sid, "script").feedback.startswith("Desenvolva o caso")
        assert s.get(Story, sid).briefing["exact_duration"] is True
    orchestrator.approve(sid)
    story = run_story(sid)
    assert story.stage == "rendering", "a arte já aprovada não pede aprovação de novo"
    with session() as s:
        assert repo.current_artifact(s, sid, "concept").version == concept
        assert repo.current_artifact(s, sid, "style_bible").version == style
    assert _video_seconds(sid) == pytest.approx(60.0, abs=0.05)


def test_series_duration(client_id):
    sid = development.create_series(client_id, "Uma médica que vê acontecer o que estudou", 2, 45)
    development.write_bible(sid)
    development.approve_bible(sid)
    with session() as s:
        ch1 = s.scalar(select(Story.id).where(Story.series_id == sid, Story.chapter == 1))
    _to(ch1, "rendering")
    assert development.set_series_duration(sid, 179, True) == []
    with session() as s:
        assert s.get(Story, ch1).briefing["target_duration_s"] == 45       # sem --chapters: só os próximos
    assert development.set_series_duration(sid, 179, True, apply_to_chapters=True) == [1]
    orchestrator.approve(ch1)
    ch2 = development.start_chapter(sid, 2)
    with session() as s:
        b = s.get(Story, ch2).briefing
        assert (b["target_duration_s"], b["exact_duration"]) == (179, True)
        assert s.get(Story, ch1).briefing["exact_duration"] is True
