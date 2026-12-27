"""Repositories for scripts and their scene breakdowns."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from videoforge.db.models.script import Scene, Script
from videoforge.db.repositories.base import SQLAlchemyRepository


class ScriptRepository(SQLAlchemyRepository[Script]):
    model = Script  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def create_script(
        self,
        *,
        project_id: int,
        title: str = "",
        topic: str = "",
        tone: str = "informative",
        language: str = "en",
        content: str = "",
        outline: Optional[list] = None,
        word_count: int = 0,
        model_used: str = "",
    ) -> Script:
        script = Script(
            project_id=project_id,
            title=title,
            topic=topic,
            tone=tone,
            language=language,
            content=content,
            outline=outline or [],
            word_count=word_count,
            status="generated",
            model_used=model_used,
        )
        return self.add(script)

    def get_with_scenes(self, script_id: int) -> Optional[Script]:
        script = self.get(script_id)
        if script is None:
            return None
        # Touch the lazy collection so callers get scenes eagerly.
        _ = script.scenes
        return script

    def list_by_project(self, project_id: int) -> list[Script]:
        stmt = select(Script).where(Script.project_id == project_id).order_by(Script.id.desc())
        return list(self.session.scalars(stmt))

    def add_scenes(self, script: Script, scenes: list[Scene]) -> list[Scene]:
        for scene in scenes:
            if scene.script_id is None:
                scene.script_id = script.id
            if scene.project_id is None:
                scene.project_id = script.project_id
            self.session.add(scene)
        self.session.flush()
        return scenes


class SceneRepository(SQLAlchemyRepository[Scene]):
    model = Scene  # type: ignore[assignment]

    def __init__(self, session: Session) -> None:
        super().__init__(session)

    def list_by_script(self, script_id: int) -> list[Scene]:
        stmt = select(Scene).where(Scene.script_id == script_id).order_by(Scene.index)
        return list(self.session.scalars(stmt))

    def total_duration(self, script_id: int) -> float:
        return sum(s.duration_seconds or 0.0 for s in self.list_by_script(script_id))
