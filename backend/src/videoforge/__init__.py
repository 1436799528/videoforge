"""VIDEOFORGE AI - local-first autonomous video production platform.

This package is the backend service. It exposes:

* a strongly-typed, centralised :mod:`videoforge.core.config` module,
* a structured logging stack (:mod:`videoforge.core.logging`),
* a declarative database layer (:mod:`videoforge.db`),
* an extensible, permissioned skill registry (:mod:`videoforge.skills`),
* an autonomous agent orchestrator (:mod:`videoforge.agents`),
* multimedia services (FFmpeg / Whisper / Piper) that degrade gracefully,
* and an HTTP API built on FastAPI (:mod:`videoforge.api`).

The platform is designed to run on commodity hardware (e.g. an Intel
i7-8550U with 8 GB RAM and no dedicated GPU) and to operate without any
mandatory paid API.
"""

from videoforge.core.config import AppConfig, get_config

__version__ = "0.1.0"
__all__ = ["AppConfig", "get_config", "__version__"]
