"""Versões da bíblia, edição manual validada, restauração, diferença e a regra do próximo capítulo."""

import pytest
from sqlalchemy import select

from studio.db import session
from studio.db.models import BibleVersion, Series, Story
from studio.pipeline import development, orchestrator
from tests.helpers import run_story


@pytest.fixture
def series_id(client_id):
    sid = development.create_series(client_id, "Dois irmãos abrem uma padaria", 3, 30, images="placeholder")
    development.request_bible(sid)          # no teste, a fila roda na hora
    with session() as s:
        se = s.get(Series, sid)
        assert (se.bible_status, se.bible_version, se.approved) == ("idle", 1, False)
    return sid


def _bible(sid) -> dict:
    with session() as s:
        return s.get(Series, sid).bible


def test_every_version_is_kept(series_id):
    development.request_bible(series_id, "mais humor")
    versions = development.bible_versions(series_id)
    assert [(v.version, v.author, v.note) for v in versions] == [(2, "agent", "mais humor"), (1, "agent", "")]


def test_manual_edit_is_validated(series_id):
    data = _bible(series_id)
    data["title"] = "O Fermento"
    data["chapters"][1]["summary"] = "Os irmãos brigam pela receita da avó."
    development.save_bible(series_id, data, "título novo")
    with session() as s:
        se = s.get(Series, series_id)
        assert (se.title, se.bible_version, se.approved) == ("O Fermento", 2, False)
        assert s.scalar(select(BibleVersion.author).where(BibleVersion.version == 2,
                                                          BibleVersion.series_id == series_id)) == "user"

    broken = _bible(series_id)
    broken["setups"][0]["payoff_chapter"] = 9
    with pytest.raises(development.BibleInvalid) as e:
        development.save_bible(series_id, broken)
    assert e.value.problems
    _, found = development.check_bible(series_id, {"title": "só isso"})
    assert found and any("chapters" in p or "logline" in p for p in found)


def test_produced_chapters_cannot_change(series_id):
    development.approve_bible(series_id, start=True)
    edited = _bible(series_id)
    before = edited["chapters"][0]["summary"]
    edited["chapters"][0]["summary"] = "Outra coisa"
    bible, _ = development.check_bible(series_id, edited)
    assert bible.chapters[0].summary == before          # o editor trava; aqui é a garantia
    edited["chapters"] = edited["chapters"][:0]
    _, found = development.check_bible(series_id, edited)
    assert any("já foi produzido" in p for p in found)


def test_restore_and_diff(series_id):
    v1 = _bible(series_id)
    changed = {**v1, "title": "Outro título", "tone": "Drama seco"}
    development.save_bible(series_id, changed)
    diff = development.diff_bible(v1, changed)
    assert {d["label"] for d in diff} == {"Título", "Tom"} and all(d["change"] == "changed" for d in diff)
    development.restore_bible(series_id, 1)
    with session() as s:
        se = s.get(Series, series_id)
        assert se.bible_version == 3 and se.bible["title"] == v1["title"]
    assert development.bible_versions(series_id)[0].note == "Restaurada da v1"
    with pytest.raises(development.DevelopmentError, match="versão 9"):
        development.restore_bible(series_id, 9)


def test_approval_marks_the_version(series_id):
    development.approve_bible(series_id, start=False)
    v = development.bible_versions(series_id)[0]
    assert v.approved_at is not None


def test_next_chapter_waits_for_the_art(series_id):
    ch1 = development.approve_bible(series_id, start=True)
    run_story(ch1)                                        # para no roteiro
    with pytest.raises(development.DevelopmentError, match="arte do capítulo 1"):
        development.start_chapter(series_id, 2)
    ch2 = development.start_chapter(series_id, 2, force=True)
    with session() as s:
        assert s.get(Story, ch2).chapter == 2
        assert development.previous_art_pending(s, series_id, 3) == 2
    orchestrator.approve(ch1)                             # roteiro aprovado: ainda falta a arte
    with session() as s:
        assert development.previous_art_pending(s, series_id, 2) == 1


def test_failed_bible_can_be_retried(series_id, monkeypatch):
    original = development.write_bible

    def boom(*a, **k):
        raise RuntimeError("Gemini fora do ar")

    monkeypatch.setattr(development, "write_bible", boom)
    development.request_bible(series_id, "ajuste")
    with session() as s:
        se = s.get(Series, series_id)
        assert se.bible_status == "failed" and "Gemini fora do ar" in se.bible_error
    monkeypatch.setattr(development, "write_bible", original)
    development.retry_bible(series_id)
    with session() as s:
        se = s.get(Series, series_id)
        assert (se.bible_status, se.bible_error, se.bible_version) == ("idle", "", 2)
    assert development.bible_versions(series_id)[0].note == "ajuste"
    with pytest.raises(development.DevelopmentError, match="não falhou"):
        development.retry_bible(series_id)


def test_cannot_approve_while_writing(series_id):
    with session() as s:
        s.get(Series, series_id).bible_status = "writing"
    with pytest.raises(development.DevelopmentError, match="sendo reescrita"):
        development.approve_bible(series_id)
    with pytest.raises(development.DevelopmentError, match="já está sendo escrita"):
        development.request_bible(series_id, "outra")
