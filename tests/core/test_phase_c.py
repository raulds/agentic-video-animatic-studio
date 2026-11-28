"""Fase C no núcleo: perfil do cliente, refazer com instrução, editar fala, arquivo, previsão de custo,
plantações proporcionais, replanejamento do arco e a entrevista em streaming."""

import asyncio

import pytest
from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart, UserPromptPart
from pydantic_core import to_jsonable_python
from sqlalchemy import select

from studio.agents.series_writer import setup_range
from studio.config import settings
from studio.db import session
from studio.db.models import Artifact, Asset, Client, Interview, Series, Story
from studio.pipeline import clients, development, orchestrator, repo
from studio.schemas import Briefing
from studio.schemas.interview import StorySheet
from tests.helpers import run_story


def _new_story(client_id, idea="Um gato que estuda para o ENEM") -> Story:
    with session() as s:
        st = Story(client_id=client_id, briefing=Briefing(idea=idea, target_duration_s=30).model_dump(mode="json"),
                   options={"images": "placeholder", "review": False}, stage="concept", status="running")
        s.add(st)
        s.flush()
        return st.id


def _to(story_id, stage: str):
    """Aprova os checkpoints até chegar na etapa pedida."""
    story = run_story(story_id)
    while story.stage != stage:
        assert story.status == "awaiting_approval", (story.stage, story.status, story.status_reason)
        orchestrator.approve(story_id)
        story = run_story(story_id)
    return story


# ------------------------------------------------------------------ C5

DRAFT_PROFILE = """name = "Revisio"
description = "HIPÓTESE: app de revisão para provas."
audience = "Estudantes"
tone = "Leve"
call_to_action = "Baixe o app"
"""


@pytest.fixture
def clients_dir(tmp_path, monkeypatch):
    """Um perfil rascunho próprio do teste (o clients/revisio.toml de verdade muda com o uso)."""
    (tmp_path / "revisio.toml").write_text(DRAFT_PROFILE, encoding="utf-8")
    monkeypatch.setattr(settings, "clients_dir", tmp_path)
    return tmp_path


def test_client_profile_roundtrip(clients_dir):
    profile = clients.load("revisio")
    assert profile.draft_fields() == ["description"]
    fixed = profile.model_copy(update={"description": "App de revisão espaçada para o ENEM.",
                                       "values": ["constância", 'aspas "assim"'], "notes": "linha 1\nlinha 2"})
    clients.save("revisio", fixed)
    assert clients.load("revisio") == fixed and not fixed.draft_fields()
    with session() as s:
        assert s.scalar(select(Client.profile).where(Client.slug == "revisio"))["values"][1] == 'aspas "assim"'
    with pytest.raises(clients.ClientError, match="Já existe"):
        clients.save("revisio", fixed, create=True)
    with pytest.raises(clients.ClientError, match="identificador"):
        clients.save("Nome Ruim", fixed, create=True)
    clients.save("outra-marca", fixed.model_copy(update={"name": "Outra"}), create=True)
    assert [slug for slug, _ in clients.list_profiles()] == ["outra-marca", "revisio"]


# ------------------------------------------------------------------ C3

def test_edit_line_keeps_the_rest(client_id):
    sid = _new_story(client_id)
    story = run_story(sid)
    assert (story.stage, story.status) == ("script", "awaiting_approval")
    with session() as s:
        script = repo.load(s, sid, "script")
        before = {o: a.version for o, a in repo.current_assets(s, sid).items()}
        casting = repo.current_artifact(s, sid, "casting").version
    first, second = script.all_lines()[0], script.all_lines()[1]
    long_text = " ".join(["uma fala bem mais longa do que antes"] * 12)     # passa do alvo de duração
    version = orchestrator.edit_line(sid, first.id, text=long_text, emotion="gritando de alegria")
    story = run_story(sid)
    assert (story.stage, story.status) == ("script", "awaiting_approval")   # sem corte automático
    with session() as s:
        art = repo.current_artifact(s, sid, "script")
        assert art.version == version and art.feedback.startswith("[edição] fala")
        line = repo.load(s, sid, "script").all_lines()[0]
        assert (line.text, line.emotion) == (long_text, "gritando de alegria")
        after = {o: a.version for o, a in repo.current_assets(s, sid).items()}
        assert after[f"line:{first.id}"] == before[f"line:{first.id}"] + 1
        assert after[f"line:{second.id}"] == before[f"line:{second.id}"]
        assert repo.current_artifact(s, sid, "casting").version == casting
    with pytest.raises(ValueError, match="Nada mudou"):
        orchestrator.edit_line(sid, first.id, text=long_text)
    orchestrator.approve(sid)
    with pytest.raises(ValueError, match="espera a sua aprovação"):
        orchestrator.edit_line(sid, second.id, text="outra")


# ------------------------------------------------------------------ C2

def test_redo_with_instruction(client_id):
    sid = _new_story(client_id)
    _to(sid, "rendering")
    orchestrator.redo(sid, "shot:1", "a Ana sorrindo, com a caneta na mão")
    _to(sid, "rendering")
    with session() as s:
        shot = repo.current_asset(s, sid, "shot:1")
        assert shot.version == 2 and shot.meta["instruction"] == "a Ana sorrindo, com a caneta na mão"
        assert "a Ana sorrindo" in shot.meta["image_prompt"]
        line_id = repo.load(s, sid, "script").all_lines()[0].id
    orchestrator.redo(sid, "shot:1")                                   # sem instrução: a anterior continua
    orchestrator.redo(sid, f"line:{line_id}", "sussurrando, com medo")
    _to(sid, "rendering")
    with session() as s:
        assert repo.current_asset(s, sid, "shot:1").meta["instruction"].startswith("a Ana sorrindo")
        line = repo.current_asset(s, sid, f"line:{line_id}")
        assert line.meta["emotion"] == "sussurrando, com medo" and line.meta["emotion_override"]
        assert line.meta["style"].startswith("sussurrando, com medo")
    with pytest.raises(ValueError, match="só vale"):
        orchestrator.redo(sid, "sound", "mais alto")


# ------------------------------------------------------------------ C9, C10, C7

def test_archive(client_id):
    sid = _new_story(client_id)
    with pytest.raises(development.DevelopmentError, match="andamento"):
        development.set_archived(Story, sid, True)
    run_story(sid)
    development.set_archived(Story, sid, True)
    with session() as s:
        assert s.get(Story, sid).archived_at is not None
    development.set_archived(Story, sid, False)
    with session() as s:
        assert s.get(Story, sid).archived_at is None


def test_setup_range_grows_with_chapters():
    assert [setup_range(n) for n in (1, 3, 6, 9, 15)] == [(1, 2), (2, 4), (2, 4), (3, 6), (5, 10)]


# ------------------------------------------------------------------ C6

@pytest.fixture
def series_with_script(client_id):
    sid = development.create_series(client_id, "Dois irmãos e uma padaria", 3, 30, images="placeholder", review=False)
    development.request_bible(sid)
    ch1 = development.approve_bible(sid, start=True)
    run_story(ch1)
    orchestrator.approve(ch1)            # roteiro do capítulo 1 aprovado
    return sid


def test_proposal_accept(series_with_script):
    sid = series_with_script
    with session() as s:
        assert development.replan_chapter(s, sid) == 1
        version = s.get(Series, sid).bible_version
    development.request_proposal(sid)
    with session() as s:
        se = s.get(Series, sid)
        assert se.bible_status == "idle" and se.proposal["status"] == "pending"
        assert se.proposal["chapter"] == 1 and se.bible_version == version      # nada muda até aceitar
    development.accept_proposal(sid)
    with session() as s:
        se = s.get(Series, sid)
        assert se.bible_version == version + 1 and se.approved and se.proposal["status"] == "accepted"
    assert development.bible_versions(sid)[0].note == "Replanejamento depois do capítulo 1"
    assert development.bible_versions(sid)[0].approved_at is not None


def test_proposal_discard_and_stale(series_with_script):
    sid = series_with_script
    development.request_proposal(sid)
    development.discard_proposal(sid)
    with pytest.raises(development.DevelopmentError, match="Não há proposta"):
        development.accept_proposal(sid)
    development.request_proposal(sid)
    development.request_bible(sid, "outro ajuste")                       # a bíblia mudou depois da proposta
    with pytest.raises(development.DevelopmentError, match="mudou desde a proposta"):
        development.accept_proposal(sid)


def test_cost_estimate_uses_done_chapters(client_id):
    from studio.api import views
    sid = development.create_series(client_id, "Uma confeiteira detetive", 2, 30, images="placeholder", review=False)
    development.request_bible(sid)
    ch1 = development.approve_bible(sid, start=True)
    with session() as s:
        se = s.get(Series, sid)
        assert views.chapter_cost_estimate(s, se, {}).per_chapter_brl is None
    _to(ch1, "done")
    with session() as s:
        se = s.get(Series, sid)
        est = views.chapter_cost_estimate(s, se, {1: s.get(Story, ch1)})
        assert est.based_on == 1 and est.per_chapter_brl == views._cost_brl(s, ch1)


# ------------------------------------------------------------------ C1

def test_interview_streams_the_message(client_id):
    iid = development.start_interview(client_id, "Um gato detetive", {"images": "placeholder"},
                                      StorySheet(kind="serie", chapters=3, duration_s=30))
    seen = []

    async def on(message, restarted):
        seen.append(message)

    turn = asyncio.run(development.interview_turn_stream(iid, "A ideia: Um gato detetive", on))
    assert len(seen) > 2 and seen[-1] == turn.message and all(seen[-1].startswith(m) for m in seen)
    with session() as s:
        assert s.get(Interview, iid).transcript[-1]["text"] == turn.message


def test_legacy_tool_history_still_works(client_id):
    """Entrevistas de antes (saída por ferramenta) continuam com a saída em JSON nativo."""
    iid = development.start_interview(client_id, "Uma vaca astronauta", {}, StorySheet(kind="avulsa", duration_s=30))
    legacy = [ModelRequest(parts=[UserPromptPart("A ideia: Uma vaca astronauta")]),
              ModelResponse(parts=[ToolCallPart("final_result", {"message": "Quem assiste?", "sheet": {},
                                                                 "ready": False}, tool_call_id="x")]),
              ModelRequest(parts=[ToolReturnPart("final_result", "Final result processed.", tool_call_id="x")])]
    with session() as s:
        iv = s.get(Interview, iid)
        iv.messages = to_jsonable_python(legacy)
        iv.transcript = [{"role": "user", "text": "A ideia: Uma vaca astronauta"},
                         {"role": "agent", "text": "Quem assiste?", "options": []}]
    turn = development.interview_turn(iid, "Crianças de 8 anos")
    assert turn.message
    with session() as s:
        parts = [type(p).__name__ for m in s.get(Interview, iid).messages for p in m["parts"]]
        assert "ToolCallPart" not in str(parts)


def test_line_and_shot_versions_are_kept(client_id):
    """Sanidade: as versões antigas continuam no histórico depois de refazer."""
    sid = _new_story(client_id)
    _to(sid, "rendering")
    orchestrator.redo(sid, "shot:2", "mais escuro")
    _to(sid, "rendering")
    with session() as s:
        versions = s.scalars(select(Asset.version).where(Asset.story_id == sid, Asset.owner == "shot:2")).all()
        assert sorted(versions) == [1, 2]
        assert s.scalar(select(Artifact.version).where(Artifact.story_id == sid, Artifact.kind == "script",
                                                       Artifact.is_current))
