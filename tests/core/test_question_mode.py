"""Modo pergunta: o capítulo termina numa decisão A/B/C, o seguinte abre com a resposta, e a
protagonista erra cerca de 1 em cada 3."""

import pytest

from studio import fakes
from studio.agents.deps import StudioDeps
from studio.agents.screenwriter import question_problems as script_problems
from studio.agents.series_writer import SeriesDeps, question_problems, wrong_range
from studio.db import session
from studio.db.models import Series, Story
from studio.pipeline import development, orchestrator, repo
from studio.schemas import Briefing, ClientProfile, Script, TargetQuestion
from studio.schemas.interview import StorySheet
from studio.schemas.series import SeriesBible
from tests.helpers import run_story

CLIENT = ClientProfile(name="x", description="x", audience="x", tone="x")
QUESTION = TargetQuestion(
    text="Homem, 58 anos, dor torácica há 40 minutos, supra de ST em DII, DIII e aVF. A conduta inicial é: "
         "A) trombólise imediata B) cateterismo em até 90 minutos C) teste ergométrico",
    answer="B", explanation="Com hemodinâmica disponível em até 90 minutos, angioplastia primária.")


# ------------------------------------------------------------------ regras da bíblia

def _bible(n: int, right: dict[int, bool | None]) -> SeriesBible:
    deps = SeriesDeps(client=CLIENT, idea="Nina", chapters=n, chapter_duration_s=60,
                      platform="instagram", format="9:16", episode_mode="pergunta")
    bible = SeriesBible.model_validate(fakes.bible(deps, []))
    return bible.model_copy(update={"episode_mode": "pergunta", "chapters": [
        c.model_copy(update={"protagonist_right": right.get(c.number, True)}) for c in bible.chapters]})


def test_wrong_range():
    assert wrong_range(2) == (0, 2)            # poucas perguntas: sem regra
    assert wrong_range(5) == (1, 3)
    assert wrong_range(19) == (4, 9)


def test_bible_needs_her_to_be_wrong_sometimes():
    always_right = _bible(6, {})
    assert any("precisa errar" in p for p in question_problems(always_right, 6, []))
    ok = _bible(6, {2: False, 5: False})
    assert question_problems(ok, 6, []) == []
    missing = _bible(6, {2: False, 3: None, 5: False})
    assert any("protagonist_right" in p for p in question_problems(missing, 6, []))


def test_fake_bible_follows_the_rules():
    bible = _bible(10, {})
    deps = SeriesDeps(client=CLIENT, idea="Nina", chapters=10, chapter_duration_s=60,
                      platform="instagram", format="9:16", episode_mode="pergunta")
    raw = SeriesBible.model_validate(fakes.bible(deps, []))
    assert question_problems(raw, 10, []) == []
    assert all(c.topic for c in raw.chapters) and bible.episode_mode == "pergunta"


# ------------------------------------------------------------------ regras do roteiro

def _deps(bible: SeriesBible, chapter: int, previous=None) -> StudioDeps:
    return StudioDeps(client=CLIENT, briefing=Briefing(idea="Nina", target_duration_s=60),
                      series=bible, chapter=chapter, previous_question=previous)


def test_script_ends_on_the_question():
    bible = _bible(4, {2: False})
    deps = _deps(bible, 2)
    script = Script.model_validate(fakes.script(deps, []))
    assert script_problems(deps, script) == []
    assert script.final_question.protagonist_choice != script.final_question.answer     # ela erra no 2

    lied = script.model_copy(update={"final_question": script.final_question.model_copy(
        update={"protagonist_choice": script.final_question.answer})})
    assert any("ERRA" in p for p in script_problems(deps, lied))
    assert any("final_question" in p for p in script_problems(deps, script.model_copy(
        update={"final_question": None})))


def test_next_chapter_opens_with_the_answer_and_the_last_closes():
    bible = _bible(3, {})
    first = Script.model_validate(fakes.script(_deps(bible, 1), []))
    deps = _deps(bible, 2, first.final_question)
    second = Script.model_validate(fakes.script(deps, []))
    assert second.resolves_previous and script_problems(deps, second) == []
    assert any("resolves_previous" in p for p in script_problems(deps, second.model_copy(
        update={"resolves_previous": ""})))
    assert "abra com a resposta" in deps.question_prompt()

    last = _deps(bible, 3, second.final_question)
    closing = Script.model_validate(fakes.script(last, []))
    assert closing.final_question is None and script_problems(last, closing) == []
    assert any("último capítulo" in p for p in script_problems(last, closing.model_copy(
        update={"final_question": second.final_question})))


def test_caso_mode_is_untouched():
    bible = _bible(3, {}).model_copy(update={"episode_mode": "caso"})
    deps = _deps(bible, 1)
    script = Script.model_validate(fakes.script(deps, []))
    assert script.final_question is None and script_problems(deps, script) == []


# ------------------------------------------------------------------ do começo ao capítulo 2

@pytest.fixture
def series_id(client_id):
    iid = development.start_interview(client_id, "Nina vive no dia seguinte o que estudou", {"images": "placeholder"},
                                      StorySheet(kind="serie", chapters=4, duration_s=30, episode_mode="pergunta"))
    development.interview_turn(iid, "A ideia: Nina vive no dia seguinte o que estudou")
    assert development.interview_turn(iid, "Pode escrever").ready
    sid, _ = development.finish_interview(iid)
    return sid


def test_series_in_question_mode(series_id):
    with session() as s:
        se = s.get(Series, series_id)
        bible = SeriesBible.model_validate(se.bible)
        assert se.briefing["episode_mode"] == "pergunta"
    assert bible.episode_mode == "pergunta"
    assert [c.protagonist_right for c in bible.chapters] == [True, False, True, None]

    ch1 = development.approve_bible(series_id, start=True)
    assert run_story(ch1).status == "awaiting_approval"
    with session() as s:
        q1 = repo.load(s, ch1, "script").final_question
    assert q1 and q1.protagonist_choice == q1.answer
    orchestrator.approve(ch1)

    ch2 = development.start_chapter(series_id, 2, force=True, question=QUESTION)
    with session() as s:
        assert Briefing.model_validate(s.get(Story, ch2).briefing).question == QUESTION
        assert repo.context(s, ch2).previous_question == q1
    run_story(ch2)
    with session() as s:
        script = repo.load(s, ch2, "script")
    assert script.resolves_previous and script.final_question.protagonist_choice != script.final_question.answer


def test_switching_an_existing_series_rewrites_the_bible(client_id, monkeypatch):
    sid = development.create_series(client_id, "Nina", 3, 30, "9:16", "instagram", "", "placeholder", 8.0)
    development.write_bible(sid)
    ch1 = development.approve_bible(sid, start=True)
    run_story(ch1)
    asked = []
    monkeypatch.setattr(development, "request_bible", lambda series_id, feedback=None: asked.append(feedback))

    assert development.set_episode_mode(sid, "pergunta") is True
    assert development.set_episode_mode(sid, "pergunta") is False          # já está: nada a fazer
    assert len(asked) == 1 and "PERGUNTA NO FINAL" in asked[0]
    with pytest.raises(development.DevelopmentError, match="desconhecido"):
        development.set_episode_mode(sid, "quiz")

    development.write_bible(sid, asked[0])
    with session() as s:
        se = s.get(Series, sid)
        bible = SeriesBible.model_validate(se.bible)
        assert se.bible_version == 2 and not se.approved
    assert bible.episode_mode == "pergunta"
    assert bible.chapters[1].protagonist_right is not None and bible.chapters[2].protagonist_right is None
