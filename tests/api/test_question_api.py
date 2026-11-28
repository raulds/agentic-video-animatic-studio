"""Modo pergunta pela API: criar a série no formato, começar o capítulo com a questão-alvo e trocar o formato."""

import pytest
from fastapi.testclient import TestClient

from studio.api.app import create_app

QUESTION = {"text": "Mulher, 24 anos, febre e disúria há 2 dias, sem sinais de gravidade. A conduta é: "
                    "A) urocultura e esperar B) antibiótico empírico C) internar",
            "answer": "B", "explanation": "Cistite não complicada: trata empiricamente."}


@pytest.fixture(scope="module")
def api():
    return TestClient(create_app())


def test_question_mode_by_api(api, client_id):
    r = api.post("/api/series", json={"idea": "Nina vive no plantão o que estudou na véspera", "chapters": 3,
                                      "duration": 30, "images": "placeholder", "episode_mode": "pergunta"})
    ref = r.json()["short_id"]
    series = api.get(f"/api/series/{ref}").json()
    assert series["episode_mode"] == "pergunta" and series["bible"]["episode_mode"] == "pergunta"
    assert [c["protagonist_right"] for c in series["chapters"]] == [True, False, None]
    assert all(c["topic"] for c in series["chapters"])

    assert api.post(f"/api/series/{ref}/bible/approve", json={"start": False}).status_code == 200
    bad = api.post(f"/api/series/{ref}/chapters", json={"number": 1, "question": {"text": "curta", "answer": ""}})
    assert bad.status_code == 422
    r = api.post(f"/api/series/{ref}/chapters", json={"number": 1, "question": QUESTION})
    assert r.status_code == 201
    story = api.get(f"/api/stories/{r.json()['short_id']}").json()
    assert story["briefing"]["question"]["answer"] == "B"

    out = api.put(f"/api/series/{ref}/duration", json={"duration_s": 30, "exact": True, "episode_mode": "caso"}).json()
    assert out["series"]["episode_mode"] == "caso"
    after = api.get(f"/api/series/{ref}").json()
    assert after["bible_version"] == 2 and after["bible"]["episode_mode"] == "caso" and not after["approved"]


def test_interview_asks_for_engagement(api, client_id):
    r = api.post("/api/interviews", json={"idea": "Nina vive no plantão o que estudou", "kind": "serie",
                                          "chapters": 3, "duration": 30, "episode_mode": "pergunta"})
    detail = r.json()
    assert "engagement" in detail["required"] and detail["sheet"]["episode_mode"] == "pergunta"
    assert detail["labels"]["engagement"] == "Interação com o público"
