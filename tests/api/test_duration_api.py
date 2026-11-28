"""Duração exata pela API: criar com a opção, mudar a duração da série e reabrir o roteiro."""

import uuid

import pytest
from fastapi.testclient import TestClient

from studio.api.app import create_app
from studio.pipeline import orchestrator
from tests.helpers import run_story


@pytest.fixture(scope="module")
def api():
    return TestClient(create_app())


def test_series_duration_and_reopen(api, client_id):
    r = api.post("/api/series", json={"idea": "Uma médica que vê acontecer o que estudou", "chapters": 2,
                                      "duration": 30, "images": "placeholder", "exact_duration": True})
    ref = r.json()["short_id"]
    series = api.get(f"/api/series/{ref}").json()
    assert series["briefing"]["exact_duration"] is True
    assert api.post(f"/api/series/{ref}/bible/approve", json={}).status_code == 200
    story_ref = api.get(f"/api/series/{ref}").json()["chapters"][0]["story"]["short_id"]
    detail = api.get(f"/api/stories/{story_ref}").json()
    assert detail["duration"]["exact"] is True and detail["duration"]["target_s"] == 30

    out = api.put(f"/api/series/{ref}/duration", json={"duration_s": 40, "exact": True, "apply_to_chapters": True}).json()
    assert out["series"]["briefing"]["duration"] == 40 and out["reopen_chapters"] == []   # ainda sem roteiro
    assert api.get(f"/api/stories/{story_ref}").json()["duration"]["target_s"] == 40

    # reabrir só depois do roteiro aprovado
    story_id = uuid.UUID(api.get(f"/api/stories/{story_ref}").json()["id"])
    run_story(story_id)
    assert api.post(f"/api/stories/{story_ref}/reopen", json={"feedback": "mais longo"}).status_code == 409
    orchestrator.approve(story_id)
    run_story(story_id)
    r = api.post(f"/api/stories/{story_ref}/reopen", json={"feedback": "Desenvolva para 60 s", "duration_s": 60})
    assert r.status_code == 200 and r.json()["stage"] == "script" and r.json()["duration"]["target_s"] == 60
    assert r.json()["duration"]["exact"] is True       # vazio: mantém a duração exata
