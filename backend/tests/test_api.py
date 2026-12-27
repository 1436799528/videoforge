"""HTTP API integration tests (Milestone 4/7 surface).

These run the real FastAPI application through TestClient against a temporary
data directory. LLM generation falls back to the deterministic template when
Ollama is unavailable, so assertions avoid coupling to model output.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest

_WORKSPACE = Path(tempfile.mkdtemp(prefix="vf_api_tests_"))
os.environ["VIDEOFORGE_DATA_DIR"] = str(_WORKSPACE / "data")
os.environ["VIDEOFORGE_TEMP_DIR"] = str(_WORKSPACE / "data" / "tmp")
os.environ["VIDEOFORGE_DATABASE_URL"] = f"sqlite:///{_WORKSPACE / 'api.db'}"
os.environ["VIDEOFORGE_ENVIRONMENT"] = "test"
os.environ["VIDEOFORGE_LOG_FORMAT"] = "text"

from fastapi.testclient import TestClient  # noqa: E402

from videoforge.api.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as client:
        yield client


@pytest.fixture(scope="module")
def project_id(client) -> int:
    response = client.post(
        "/api/projects",
        json={"name": "API Test Project", "topic": "tidal energy", "video_type": "long_form"},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "VIDEOFORGE AI"
    assert "resources" in body and "skills" in body


def test_create_project_validation_error(client):
    response = client.post("/api/projects", json={"name": ""})
    assert response.status_code == 422


def test_list_projects(client, project_id):
    response = client.get("/api/projects")
    assert response.status_code == 200
    ids = [p["id"] for p in response.json()]
    assert project_id in ids


def test_script_generate_and_update(client, project_id):
    response = client.post(
        f"/api/projects/{project_id}/scripts/generate",
        json={"topic": "tidal energy", "word_count": 150},
    )
    assert response.status_code == 201, response.text
    script_id = response.json()["script_id"]
    assert response.json()["content"].strip()

    update = client.put(f"/api/scripts/{script_id}", json={"content": "A revised, original script."})
    assert update.status_code == 200
    assert update.json()["word_count"] == 4


def test_scene_generation(client, project_id):
    gen = client.post(
        f"/api/projects/{project_id}/scripts/generate",
        json={"topic": "tidal energy", "word_count": 120},
    )
    assert gen.status_code == 201
    script_id = gen.json()["script_id"]

    response = client.post(f"/api/scripts/{script_id}/scenes/generate", params={"target_scenes": 3})
    assert response.status_code == 201, response.text
    scenes = client.get(f"/api/scripts/{script_id}/scenes")
    assert scenes.status_code == 200
    assert len(scenes.json()) >= 1


def test_skills_catalogue_and_toggle(client):
    response = client.get("/api/skills")
    assert response.status_code == 200
    skills = response.json()
    ids = {s["skill_id"] for s in skills}
    assert {"llm.generate", "ffmpeg.probe"} <= ids

    toggle = client.post("/api/skills/system.noop/toggle", json={"enabled": False})
    assert toggle.status_code == 200
    assert toggle.json()["enabled"] is False
    client.post("/api/skills/system.noop/toggle", json={"enabled": True})


def test_settings_roundtrip(client):
    put = client.put("/api/settings", json={"key": "ui.theme", "value": {"theme": "dark"}})
    assert put.status_code == 200
    got = client.get("/api/settings/ui.theme")
    assert got.status_code == 200
    assert got.json()["value"]["theme"] == "dark"


def test_unknown_project_404(client):
    assert client.get("/api/projects/999999").status_code == 404


def test_dashboard(client, project_id):
    response = client.get("/api/dashboard")
    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["projects"] >= 1


@pytest.mark.slow
def test_full_pipeline_via_api(client, project_id):
    response = client.post(
        "/api/pipeline/run",
        json={
            "project_id": project_id,
            "inputs": {
                "topic": "tidal energy",
                "word_count": 180,
                "target_scenes": 3,
                "sources": [
                    {
                        "title": "tidal notes",
                        "content": (
                            "Tidal barrages and stream generators convert the predictable rise and "
                            "fall of the sea into electricity. They are reliable because tides are "
                            "governed by the Moon and Sun, unlike solar or wind."
                        ),
                        "licence": "provided-by-user",
                    }
                ],
            },
        },
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "success"
    assert body["completed_stages"] == 11

    exports = client.get(f"/api/projects/{project_id}/exports")
    assert exports.status_code == 200
    assert exports.json(), "expected at least one export"
    export_id = exports.json()[0]["id"]
    file_response = client.get(f"/api/exports/{export_id}/file")
    assert file_response.status_code == 200
    assert len(file_response.content) > 10 * 1024


def teardown_module(_module):
    shutil.rmtree(_WORKSPACE, ignore_errors=True)
