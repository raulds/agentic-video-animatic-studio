"""Fase B pela API: entrevista com opções clicáveis, bíblia em segundo plano, versões e edição."""

import pytest
from fastapi.testclient import TestClient

from studio.api.app import create_app


@pytest.fixture(scope="module")
def api():
    return TestClient(create_app())


@pytest.fixture
def interview(api, client_id):
    r = api.post("/api/interviews", json={"idea": "Uma enfermeira que resolve casos no plantão", "kind": "serie",
                                          "chapters": 3, "duration": 30, "images": "placeholder"})
    assert r.status_code == 201
    return r.json()


def test_interview_flow(api, interview):
    ref = interview["short_id"]
    assert interview["status"] == "open" and len(interview["transcript"]) == 2
    assert interview["options"] and interview["labels"]["premise"]
    assert interview["required"] and interview["missing"] == []      # o falso preenche a ficha

    turn = api.post(f"/api/interviews/{ref}/messages", json={"text": "Quero ajustar a ficha"}).json()
    assert not turn["ready"] and turn["interview"]["transcript"][-2]["text"] == "Quero ajustar a ficha"

    edited = api.patch(f"/api/interviews/{ref}/sheet", json={"tone": "Leve, com humor de plantão"}).json()
    assert edited["sheet"]["tone"] == "Leve, com humor de plantão"
    assert api.patch(f"/api/interviews/{ref}/sheet", json={"inexistente": "x"}).status_code == 409

    turn = api.post(f"/api/interviews/{ref}/messages", json={"text": turn["options"][0]}).json()
    assert turn["ready"] and turn["options"] == []
    assert api.get("/api/interviews", params={"status": "open"}).status_code == 200

    done = api.post(f"/api/interviews/{ref}/finish")
    assert done.status_code == 202
    series = api.get(f"/api/series/{done.json()['short_id']}").json()
    assert series["bible_status"] == "idle" and series["bible_version"] == 1
    assert series["interview_short_id"] == ref and series["locked_chapters"] == []
    assert series["bible"]["setups"] and series["bible_markdown"].startswith("#")
    assert api.get(f"/api/interviews/{ref}").json()["status"] == "done"

    # reabrir a entrevista e terminar de novo revisa a bíblia
    assert api.post(f"/api/interviews/{ref}/reopen").json()["status"] == "open"
    api.post(f"/api/interviews/{ref}/finish")
    series = api.get(f"/api/series/{done.json()['short_id']}").json()
    assert series["bible_version"] == 2


@pytest.fixture
def series(api, client_id):
    r = api.post("/api/series", json={"idea": "Um robô que aprende a cozinhar", "chapters": 3, "duration": 30,
                                      "images": "placeholder"})
    assert r.status_code == 202
    return api.get(f"/api/series/{r.json()['short_id']}").json()


def test_bible_versions_edit_and_diff(api, series):
    ref = series["short_id"]
    assert api.post(f"/api/series/{ref}/bible/revise", json={"feedback": "mais suspense"}).status_code == 202
    versions = api.get(f"/api/series/{ref}/bible/versions").json()
    assert [(v["version"], v["is_current"], v["note"]) for v in versions] == [(2, True, "mais suspense"),
                                                                              (1, False, "")]
    v1 = api.get(f"/api/series/{ref}/bible/versions/1").json()
    assert v1["data"]["chapters"] and v1["markdown"]
    assert api.get(f"/api/series/{ref}/bible/versions/9").status_code == 404

    bible = api.get(f"/api/series/{ref}").json()["bible"]
    bible["title"] = "Panelas de Aço"
    assert api.post(f"/api/series/{ref}/bible/validate", json={"bible": bible}).json() == {"problems": []}
    saved = api.put(f"/api/series/{ref}/bible", json={"bible": bible, "note": "título"}).json()
    assert saved["title"] == "Panelas de Aço" and saved["bible_version"] == 3 and not saved["approved"]
    diff = api.get(f"/api/series/{ref}/bible/diff", params={"from": 2}).json()
    assert any(d["label"] == "Título" for d in diff)

    broken = {**bible, "chapters": []}
    r = api.put(f"/api/series/{ref}/bible", json={"bible": broken})
    assert r.status_code == 422 and r.json()["problems"]
    assert api.post(f"/api/series/{ref}/bible/validate", json={"bible": broken}).json()["problems"]

    restored = api.post(f"/api/series/{ref}/bible/restore", json={"version": 1}).json()
    assert restored["bible_version"] == 4 and restored["title"] == v1["data"]["title"]
    md = api.get(f"/api/series/{ref}/bible.md")
    assert md.status_code == 200 and "attachment" in md.headers["content-disposition"]
    assert api.post(f"/api/series/{ref}/bible/retry").status_code == 409


def test_chapters_through_the_api(api, series):
    ref = series["short_id"]
    assert api.post(f"/api/series/{ref}/chapters", json={"number": 1}).status_code == 409   # bíblia não aprovada
    first = api.post(f"/api/series/{ref}/bible/approve", json={"start": True}).json()
    assert first["short_id"]
    r = api.post(f"/api/series/{ref}/chapters", json={"number": 2})
    assert r.status_code == 409 and "arte do capítulo 1" in r.json()["detail"]
    assert api.post(f"/api/series/{ref}/chapters", json={"number": 2, "force": True}).status_code == 201
    detail = api.get(f"/api/series/{ref}").json()
    assert detail["locked_chapters"] == [1, 2]
    assert [c["story"] is not None for c in detail["chapters"]] == [True, True, False]
    versions = api.get(f"/api/series/{ref}/bible/versions").json()
    assert versions[0]["approved_at"]
