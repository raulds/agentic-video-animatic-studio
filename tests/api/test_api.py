"""A API: leitura, ações e erros, com uma história produzida pelos modelos falsos."""

import pytest
from fastapi.testclient import TestClient

from studio.api.app import create_app
from tests.helpers import run_story


@pytest.fixture(scope="module")
def api():
    return TestClient(create_app())


@pytest.fixture
def story(api, client_id):
    r = api.post("/api/stories", json={"idea": "Um gato que estuda para o ENEM", "duration": 30,
                                       "images": "placeholder"})
    assert r.status_code == 201
    return r.json()


def test_health_and_dashboard(api):
    health = api.get("/api/system/health").json()
    assert health["fake_models"] is True and health["postgres"]["ok"] and health["redis"]["ok"]
    assert set(api.get("/api/dashboard").json()) >= {"waiting", "running", "problems", "series", "total_cost_brl"}


def test_errors(api, story):
    assert api.get("/api/stories/ffffffff").status_code == 404
    r = api.post(f"/api/stories/{story['short_id']}/approve")
    assert r.status_code == 409 and "não está esperando" in r.json()["detail"]
    assert api.post(f"/api/stories/{story['short_id']}/revise", json={"feedback": ""}).status_code == 422
    assert api.post("/api/stories", json={"idea": "x"}).status_code == 422


def test_full_story_through_the_api(api, story):
    ref = story["short_id"]
    run_story(story["id"])
    detail = api.get(f"/api/stories/{ref}").json()
    assert detail["status"] == "awaiting_approval" and detail["stage"] == "script"
    assert [s["state"] for s in detail["stages"]][:2] == ["done", "waiting"]
    script = api.get(f"/api/stories/{ref}/artifacts/script").json()
    assert script["version"] == 1 and script["data"]["scenes"]
    assets = api.get(f"/api/stories/{ref}/assets").json()
    assert api.get(assets[0]["url"]).status_code == 200      # /media serve o arquivo

    assert api.post(f"/api/stories/{ref}/revise", json={"feedback": "mais curto"}).json()["status"] == "running"
    run_story(story["id"])
    versions = api.get(f"/api/stories/{ref}/artifacts/script/versions").json()
    assert [v["feedback"] for v in versions] == ["mais curto", ""]

    for stage in ("script", "art"):
        assert api.post(f"/api/stories/{ref}/approve").json()["stage"] != stage
        run_story(story["id"])
    detail = api.get(f"/api/stories/{ref}").json()
    assert detail["stage"] == "rendering" and detail["video"]["url"].endswith(".mp4")

    assert api.post(f"/api/stories/{ref}/redo", json={"owner": "shot:2"}).json()["stage"] == "production"
    run_story(story["id"])
    assert [a["version"] for a in api.get(f"/api/stories/{ref}/assets/shot:2/versions").json()] == [2, 1]
    assert api.post(f"/api/stories/{ref}/approve").json()["status"] == "done"


def test_retry_raises_the_budget(api, story):
    r = api.post(f"/api/stories/{story['short_id']}/retry", json={"budget_brl": 20})
    assert r.json()["cost"]["budget_brl"] == 20
