"""A small, framework-agnostic dependency-injection container.

We deliberately avoid a heavyweight DI library to keep dependencies minimal
and the platform easy to test. The container supports:

* singleton registration (``register``),
* factory registration (``register_factory``),
* eager/lazy resolution (``resolve``),
* and clean teardown (``clear``).

``AppContext`` wires together the configuration, logging, database session
factory, skill registry, agent orchestrator and resource monitor so that the
rest of the application receives fully constructed collaborators.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from videoforge.core.config import AppConfig, get_config
from videoforge.core.exceptions import ConfigurationError
from videoforge.core.logging import configure_logging, get_logger


@dataclass
class _Binding:
    singleton: bool
    instance: Any = None
    factory: Callable[[], Any] | None = None


class Container:
    """Minimal inversion-of-control container."""

    def __init__(self) -> None:
        self._bindings: dict[str, _Binding] = {}

    def register_instance(self, name: str, instance: Any) -> None:
        self._bindings[name] = _Binding(singleton=True, instance=instance)

    def register_factory(self, name: str, factory: Callable[[], Any], *, singleton: bool = True) -> None:
        self._bindings[name] = _Binding(singleton=singleton, factory=factory)

    def register(self, name: str, target: Any, *, singleton: bool = True) -> None:
        if isinstance(target, type) or callable(target) and not isinstance(target, type):
            self.register_factory(name, target, singleton=singleton)  # type: ignore[arg-type]
        else:
            self.register_instance(name, target)

    def resolve(self, name: str) -> Any:
        if name not in self._bindings:
            raise ConfigurationError(f"No dependency registered for '{name}'")
        binding = self._bindings[name]
        if binding.singleton:
            if binding.instance is None:
                if binding.factory is None:
                    raise ConfigurationError(f"Binding '{name}' has neither instance nor factory")
                binding.instance = binding.factory()
            return binding.instance
        if binding.factory is None:
            raise ConfigurationError(f"Non-singleton binding '{name}' has no factory")
        return binding.factory()

    def has(self, name: str) -> bool:
        return name in self._bindings

    def clear(self) -> None:
        self._bindings.clear()


@dataclass
class AppContext:
    """Top-level wiring of the running application."""

    config: AppConfig
    container: Container = field(default_factory=Container)

    def register_defaults(self) -> None:
        from videoforge.core.resource_monitor import ResourceMonitor
        from videoforge.db.session import SessionFactory
        from videoforge.skills.registry import build_registry
        from videoforge.agents.orchestrator import Orchestrator

        self.container.register_instance("config", self.config)
        self.container.register_factory(
            "resource_monitor",
            lambda: ResourceMonitor(
                max_concurrency=self.config.max_concurrency,
                max_memory_mb=self.config.max_memory_mb,
                low_memory_threshold_mb=self.config.low_memory_threshold_mb,
            ),
        )
        self.container.register_factory(
            "session_factory", lambda: SessionFactory.from_config(self.config)
        )
        self.container.register_factory(
            "skill_registry",
            lambda: build_registry(
                self.config, session_factory=self.container.resolve("session_factory")
            ),
        )
        self.container.register_factory(
            "orchestrator",
            lambda: Orchestrator(
                config=self.config,
                skill_registry=self.container.resolve("skill_registry"),
                resource_monitor=self.container.resolve("resource_monitor"),
                session_factory=self.container.resolve("session_factory"),
            ),
        )

    def resource_monitor(self) -> Any:
        return self.container.resolve("resource_monitor")

    def session_factory(self) -> Any:
        return self.container.resolve("session_factory")

    def skill_registry(self) -> Any:
        return self.container.resolve("skill_registry")

    def orchestrator(self) -> Any:
        return self.container.resolve("orchestrator")


def build_app_context(config: AppConfig | None = None) -> AppContext:
    """Construct a fully wired :class:`AppContext`."""
    config = config or get_config()
    configure_logging(level=config.log_level, fmt=config.log_format)
    ctx = AppContext(config=config)
    ctx.register_defaults()
    return ctx
