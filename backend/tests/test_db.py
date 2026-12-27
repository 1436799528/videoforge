"""Tests for the persistence layer: schema and repositories (Milestone 2)."""

from __future__ import annotations

from videoforge.db.base import Base
from videoforge.db.models.script import Scene
from videoforge.db import repositories as R


class TestSchema:
    def test_all_15_entities_registered(self):
        expected = {
            "agents", "editing_jobs", "exports", "logs", "media_assets",
            "production_tasks", "projects", "research_sources", "scenes",
            "scripts", "settings", "skills", "transcripts", "trends", "voiceovers",
        }
        assert expected <= set(Base.metadata.tables)


class TestProjectRepository:
    def test_create_project(self, db_session):
        repo = R.ProjectRepository(db_session)
        p = repo.create_project(name="My Documentary", topic="volcanoes")
        assert p.id is not None
        assert p.slug == "my-documentary"
        assert p.status == "draft"

    def test_get_by_slug(self, db_session):
        repo = R.ProjectRepository(db_session)
        repo.create_project(name="Volcano Guide", topic="volcanoes")
        found = repo.get_by_slug("volcano-guide")
        assert found is not None and found.topic == "volcanoes"


class TestScriptAndScenes:
    def test_script_with_scenes(self, db_session):
        projects = R.ProjectRepository(db_session)
        scripts = R.ScriptRepository(db_session)
        scenes = R.SceneRepository(db_session)

        p = projects.create_project(name="Doc", topic="volcanoes")
        s = scripts.create_script(
            project_id=p.id, title="Volcanos", topic="volcanoes",
            content="hello world", word_count=2, model_used="test",
        )
        scripts.add_scenes(s, [
            Scene(index=i, title=f"scene {i}", narration=f"narr {i}", duration_seconds=5.0)
            for i in range(3)
        ])
        rows = scenes.list_by_script(s.id)
        assert [r.index for r in rows] == [0, 1, 2]
        assert all(r.project_id == p.id for r in rows)
        assert scenes.total_duration(s.id) == 15.0


class TestResearchAndMedia:
    def test_source_and_trend(self, db_session):
        projects = R.ProjectRepository(db_session)
        research = R.ResearchRepository(db_session)
        p = projects.create_project(name="Doc", topic="volcanoes")
        src = research.add_source(
            project_id=p.id, title="wiki", url="https://example.org/v",
            source_type="web", licence="cc-by", content="body",
        )
        assert src.licence == "cc-by"
        research.add_trend(topic="volcanoes", project_id=p.id, score=42.0)
        trends = research.top_trends(project_id=p.id)
        assert trends and trends[0].score == 42.0

    def test_media_asset(self, db_session):
        projects = R.ProjectRepository(db_session)
        media = R.MediaRepository(db_session)
        p = projects.create_project(name="Doc", topic="volcanoes")
        asset = media.add_asset(
            project_id=p.id, filename="a.mp4", stored_path="/tmp/a.mp4",
            source="upload", licence="owned",
        )
        assert asset.licence == "owned"
        assert list(media.list_by_project(p.id))[0].id == asset.id


class TestJobsAndTasks:
    def test_editing_job_and_task(self, db_session):
        projects = R.ProjectRepository(db_session)
        jobs = R.EditingJobRepository(db_session)
        tasks = R.ProductionTaskRepository(db_session)

        p = projects.create_project(name="Doc", topic="volcanoes")
        job = jobs.create_job(project_id=p.id, name="render")
        task = tasks.add_task(
            project_id=p.id, agent_name="Scriptwriting Agent",
            task_type="script", editing_job_id=job.id,
        )
        assert job.status == "queued"
        assert task.status == "pending"
        jobs.save_checkpoint(job, {"step": 2}, progress=40.0)
        assert job.checkpoint == {"step": 2} and job.progress == 40.0


class TestCataloguesAndSettings:
    def test_agent_upsert(self, db_session):
        agents = R.AgentCatalogueRepository(db_session)
        a = agents.upsert(
            name="Scriptwriting Agent",
            agent_class="videoforge.agents.scriptwriting.ScriptwritingAgent",
            display_name="Scriptwriting", stage="script", max_steps=8,
        )
        again = agents.upsert(
            name="Scriptwriting Agent",
            agent_class="videoforge.agents.scriptwriting.ScriptwritingAgent",
            display_name="Scriptwriting v2", stage="script", max_steps=12,
        )
        assert a.id == again.id
        assert again.max_steps == 12

    def test_skill_upsert_and_toggle(self, db_session):
        skills = R.SkillCatalogueRepository(db_session)
        s = skills.upsert(skill_id="ffmpeg.probe", name="FFprobe", skill_type="ffmpeg",
                          permissions=["ffprobe"], entrypoint="ffprobe -v error")
        assert s.enabled
        skills.set_enabled("ffmpeg.probe", False)
        refreshed = skills.get(s.id)
        assert refreshed is not None and refreshed.enabled is False

    def test_settings_roundtrip(self, db_session):
        settings = R.SettingRepository(db_session)
        settings.put(key="ui.theme", value={"theme": "dark"})
        assert settings.get_value("ui.theme") == {"theme": "dark"}
