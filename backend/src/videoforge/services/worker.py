"""Persistent background worker (sections B, J).

Usage::

    python -m videoforge.services.worker

The worker:

* on startup, resumes any jobs left in ``running``/``failed`` state by a crash
  (recovery after application restart),
* then polls for jobs whose status is ``queued`` and runs them through the
  orchestrator,
* honours a configurable poll interval and exits cleanly on SIGTERM.

Jobs are single-writer: a claim table is overkill for a single-worker
deployment, but the status transitions are atomic enough for one worker.
"""

from __future__ import annotations

import os
import signal
import sys
import time

from videoforge.agents.orchestrator import Orchestrator
from videoforge.core.exceptions import VideoForgeError
from videoforge.core.logging import configure_logging, get_logger
from videoforge.services.context import get_services

logger = get_logger("videoforge.worker")

_shutdown = False


def _handle_signal(signum, _frame) -> None:  # pragma: no cover - signal path
    global _shutdown
    logger.info("shutdown signal received", signal=signum)
    _shutdown = True


def _pending_job_ids(session_factory) -> list[int]:
    with session_factory.create() as session:
        from sqlalchemy import select

        from videoforge.db.models.editing import EditingJob

        rows = session.scalars(
            select(EditingJob).where(EditingJob.status == "queued").order_by(EditingJob.id)
        ).all()
        return [row.id for row in rows]


def _interrupted_job_ids(session_factory) -> list[int]:
    """Jobs left in ``running`` by a crash — these resume automatically.

    ``failed`` jobs are terminal until the user explicitly resumes them,
    otherwise a deterministic failure would be retried on every restart.
    """
    with session_factory.create() as session:
        from sqlalchemy import select

        from videoforge.db.models.editing import EditingJob

        rows = session.scalars(
            select(EditingJob).where(EditingJob.status == "running").order_by(EditingJob.id)
        ).all()
        return [row.id for row in rows]


def main(poll_interval: float | None = None, once: bool = False) -> int:
    configure_logging(level=os.environ.get("VIDEOFORGE_LOG_LEVEL", "INFO"),
                      fmt=os.environ.get("VIDEOFORGE_LOG_FORMAT", "json"))
    services = get_services()
    interval = poll_interval or services.config.job_poll_interval_seconds
    orchestrator: Orchestrator = services.orchestrator

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    logger.info("worker started", poll_interval_seconds=interval,
                recovery="resume-interrupted-jobs")

    # Recovery pass: resume jobs that were interrupted by a crash/restart.
    for job_id in _interrupted_job_ids(services.session_factory):
        try:
            logger.info("resuming interrupted job", job_id=job_id)
            orchestrator.resume_pipeline(job_id)
        except VideoForgeError as exc:
            logger.error("resume failed", job_id=job_id, error=str(exc))
        except Exception:
            logger.exception("resume crashed", job_id=job_id)

    while not _shutdown:
        for job_id in _pending_job_ids(services.session_factory):
            try:
                logger.info("starting queued job", job_id=job_id)
                orchestrator.resume_pipeline(job_id)
            except VideoForgeError as exc:
                logger.error("job failed", job_id=job_id, error=str(exc))
            except Exception:
                logger.exception("job crashed", job_id=job_id)
        if once:
            return 0
        time.sleep(interval)
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
