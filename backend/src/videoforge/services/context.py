"""Process-wide service wiring shared by the API and the worker.

The container pattern from :mod:`videoforge.core.di` is used for the pieces
that benefit from DI (session factory, registry, orchestrator); services are
constructed once per process and reused.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from videoforge.agents.orchestrator import Orchestrator
from videoforge.core.config import AppConfig, get_config
from videoforge.core.di import build_app_context
from videoforge.core.resource_monitor import ResourceMonitor
from videoforge.db.session import SessionFactory, create_all
from videoforge.skills.registry import SkillRegistry


@dataclass
class AppServices:
    """Resolved application collaborators."""

    config: AppConfig
    session_factory: SessionFactory
    registry: SkillRegistry
    resource_monitor: ResourceMonitor
    orchestrator: Orchestrator


@lru_cache(maxsize=1)
def get_services() -> AppServices:
    """Build (once) and return the process-wide services."""
    config = get_config()
    config.ensure_dirs()

    ctx = build_app_context(config)
    session_factory = ctx.container.resolve("session_factory")
    registry = ctx.container.resolve("skill_registry")
    resource_monitor = ctx.container.resolve("resource_monitor")
    orchestrator = ctx.container.resolve("orchestrator")

    # First run: make sure the schema exists. Migrations remain the authority;
    # this only helps fresh checkouts and tests.
    try:
        create_all(session_factory)
    except Exception:
        pass  # migrations may be mid-flight; the app still starts

    # Seed the skills catalogue + agent catalogue rows (idempotent).
    try:
        with session_factory.create() as session:
            registry.sync_catalogue_to_db(session)
            _seed_agents(session, orchestrator)
            session.commit()
    except Exception:  # catalogue sync is best effort
        pass

    return AppServices(
        config=config,
        session_factory=session_factory,
        registry=registry,
        resource_monitor=resource_monitor,
        orchestrator=orchestrator,
    )


def _seed_agents(session: Any, orchestrator: Orchestrator) -> None:
    from videoforge.db.repositories.catalogue_repo import AgentCatalogueRepository

    repo = AgentCatalogueRepository(session)
    for agent in orchestrator.agents():
        described = agent.describe()
        repo.upsert(
            name=described["name"],
            agent_class=described["agent_class"],
            display_name=described["display_name"],
            description=described["description"],
            stage=described["stage"],
            max_steps=described["max_steps"],
        )
