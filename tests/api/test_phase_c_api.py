"""Fase C pela API: clientes, sons, arquivo, edição de fala, refazer com instrução, proposta de ajuste
do arco, previsão de custo e a entrevista em streaming (NDJSON)."""

import io
import json
import wave

import pytest
from fastapi.testclient import TestClient

from studio.api.app import create_app
from studio.config import settings
from tests.helpers import run_story


@pytest.fixture(scope="module")
def api():
    return TestClient(create_app())


def test_clients(api, tmp_path, monkeypatch):
    from tests.core.test_phase_c import DRAFT_PROFILE
    (tmp_path / "revisio.toml").write_text(DRAFT_PROFILE, encoding="utf-8")
    monkeypatch.setattr(settings, "clients_dir", tmp_path)
    assert api.get("/api/clients").json() == [{"slug": "revisio", "name": "Revisio", "draft": True}]
    detail = api.get("/api/clients/revisio").json()
    assert detail["draft_fields"] == ["description"] and detail["profile"]["call_to_action"]
    profile = {**detail["profile"], "description": "App de revisão espaçada."}
    saved = api.put("/api/clients/revisio", json=profile).json()
    assert not saved["draft"] and "App de revisão" in (tmp_path / "revisio.toml").read_text(encoding="utf-8")
    assert api.post("/api/clients", json={"slug": "revisio", "profile": profile}).status_code == 409
    assert api.post("/api/clients", json={"slug": "Ruim!", "profile": profile}).status_code == 422
    assert api.post("/api/clients", json={"slug": "nova-marca", "profile": {**profile, "name": "Nova"}}).status_code == 201
    assert api.get("/api/clients/nao-existe").status_code == 404


def _wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x10" * 16000)
    return buf.getvalue()


def test_sounds(api, monkeypatch):
    r = api.post("/api/sounds/upload", params={"kind": "sfx", "name": "porta rangendo", "filename": "porta.wav",
                                               "tags": "porta, madeira", "license": "CC0"}, content=_wav())
    assert r.status_code == 201, r.text
    sound = r.json()
    assert sound["source"] == "manual" and sound["tags"] == ["porta", "madeira"] and sound["duration_s"] > 0.5
    assert api.get(sound["url"]).status_code == 200
    assert any(s["id"] == sound["id"] for s in api.get("/api/sounds", params={"q": "madeira"}).json())
    assert api.post("/api/sounds/upload", params={"kind": "sfx", "name": "vazio"}, content=b"").status_code == 422
    monkeypatch.setattr(settings, "freesound_api_key", "")
    r = api.post("/api/sounds/freesound", json={"query": "door creak", "kind": "sfx", "limit": 2})
    assert r.status_code == 409 and "FREESOUND_API_KEY" in r.json()["detail"]


@pytest.fixture
def story(api, client_id):
    r = api.post("/api/stories", json={"idea": "Um gato que estuda para o ENEM", "duration": 30,
                                       "images": "placeholder", "review": False})
    return r.json()


def test_edit_line_redo_with_instruction_and_archive(api, story):
    ref = story["short_id"]
    run_story(story["id"])
    script = api.get(f"/api/stories/{ref}/artifacts/script").json()["data"]
    line = script["scenes"][0]["lines"][0]
    r = api.post(f"/api/stories/{ref}/lines/{line['id']}", json={"emotion": "rindo"})
    assert r.status_code == 200 and r.json()["status"] == "running"
    run_story(story["id"])
    versions = api.get(f"/api/stories/{ref}/artifacts/script/versions").json()
    assert versions[0]["feedback"].startswith("[edição]")
    assert api.post(f"/api/stories/{ref}/lines/9.9", json={"text": "x"}).status_code == 409

    assert api.post(f"/api/stories/{ref}/redo", json={"owner": "sound", "instruction": "mais alto"}).status_code == 409
    for _ in ("script", "art"):
        api.post(f"/api/stories/{ref}/approve")
        run_story(story["id"])
    r = api.post(f"/api/stories/{ref}/redo", json={"owner": "shot:1", "instruction": "câmera mais baixa"})
    assert r.status_code == 200
    run_story(story["id"])
    shot = api.get(f"/api/stories/{ref}/assets/shot:1/versions").json()[0]
    assert shot["meta"]["instruction"] == "câmera mais baixa"

    assert api.post(f"/api/stories/{ref}/archive", json={"archived": True}).json()["archived"]
    dash = api.get("/api/dashboard").json()
    assert all(item["story"]["short_id"] != ref for item in dash["waiting"] if item["story"])
    assert all(s["short_id"] != ref for s in api.get("/api/stories").json())
    assert any(s["short_id"] == ref for s in api.get("/api/stories", params={"archived": True}).json())
    assert not api.post(f"/api/stories/{ref}/archive", json={"archived": False}).json()["archived"]


def test_proposal_and_estimate(api, client_id):
    r = api.post("/api/series", json={"idea": "Uma padaria de irmãos", "chapters": 3, "duration": 30,
                                      "images": "placeholder", "review": False})
    ref = r.json()["short_id"]
    detail = api.get(f"/api/series/{ref}").json()
    assert detail["replan_chapter"] is None and detail["cost_estimate"]["per_chapter_brl"] is None
    assert api.post(f"/api/series/{ref}/proposal").status_code == 409          # bíblia não aprovada
    ch1 = api.post(f"/api/series/{ref}/bible/approve", json={"start": True}).json()
    run_story(ch1["story_id"])
    api.post(f"/api/stories/{ch1['short_id']}/approve")                        # roteiro aprovado
    detail = api.get(f"/api/series/{ref}").json()
    assert detail["replan_chapter"] == 1
    detail = api.post(f"/api/series/{ref}/proposal").json()
    assert detail["proposal"]["chapter"] == 1 and detail["proposal"]["diff"] and not detail["proposal"]["stale"]
    assert detail["replan_chapter"] is None and detail["job_kind"] == "proposal"
    accepted = api.post(f"/api/series/{ref}/proposal/accept").json()
    assert accepted["proposal"] is None and accepted["approved"] and accepted["bible_version"] == 2
    assert api.post(f"/api/series/{ref}/proposal/discard").status_code == 409

    assert api.post(f"/api/series/{ref}/archive", json={"archived": True}).status_code == 409   # capítulo rodando


def test_interview_stream(api, client_id):
    iv = api.post("/api/interviews", json={"idea": "Um robô jardineiro", "kind": "avulsa", "duration": 30}).json()
    ref = iv["short_id"]
    with api.stream("POST", f"/api/interviews/{ref}/stream", json={"kind": "message", "text": "Quero ajustar a ficha"}) as r:
        assert r.headers["content-type"].startswith("application/x-ndjson")
        events = [json.loads(line) for line in r.iter_lines() if line]
    deltas = [e["text"] for e in events if e["type"] == "delta"]
    assert len(deltas) >= 2 and events[-1]["type"] == "done"
    turn = events[-1]["turn"]
    assert deltas[-1] == turn["message"] and turn["interview"]["transcript"][-2]["text"] == "Quero ajustar a ficha"

    with api.stream("POST", f"/api/interviews/{ref}/stream", json={"kind": "decide"}) as r:
        last = [json.loads(line) for line in r.iter_lines() if line][-1]
    assert last["type"] == "done" and last["turn"]["ready"]
    assert api.post(f"/api/interviews/{ref}/stream", json={"kind": "message", "text": "  "}).status_code == 422
