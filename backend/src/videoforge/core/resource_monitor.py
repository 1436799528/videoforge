"""Resource monitoring and memory-aware concurrency control.

The platform targets low-power hardware (Intel i7-8550U, 8 GB RAM, no GPU).
This module samples system memory and CPU and derives a *safe* concurrency
level so heavy pipelines degrade gracefully instead of OOM-killing the host
(section G).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from videoforge.core.exceptions import ResourceExhaustedError
from videoforge.core.logging import get_logger

logger = get_logger(__name__)


def _read_cgroup_memory_limit_bytes() -> int | None:
    """Best-effort detection of a container memory limit (cgroups v1/v2)."""
    candidates = (
        "/sys/fs/cgroup/memory.max",                 # cgroups v2
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",  # cgroups v1
    )
    for path in candidates:
        try:
            with open(path, encoding="utf-8") as fh:
                raw = fh.read().strip()
            if raw and raw != "max":
                return int(raw)
        except (OSError, ValueError):
            continue
    return None


@dataclass
class ResourceSnapshot:
    available_memory_mb: float
    total_memory_mb: float
    cpu_count: int
    low_memory: bool


class ResourceMonitor:
    """Samples host resources and recommends safe concurrency."""

    def __init__(
        self,
        *,
        max_concurrency: int = 2,
        max_memory_mb: int = 1500,
        low_memory_threshold_mb: int = 300,
    ) -> None:
        self._max_concurrency = max_concurrency
        self._max_memory_mb = max_memory_mb
        self._low_memory_threshold_mb = low_memory_threshold_mb

    # --- Sampling ----------------------------------------------------------

    def available_memory_mb(self) -> float:
        try:
            import psutil  # type: ignore

            return psutil.virtual_memory().available / (1024 * 1024)
        except Exception:  # pragma: no cover - psutil optional
            return self._fallback_available_memory_mb()

    def total_memory_mb(self) -> float:
        try:
            import psutil  # type: ignore

            return psutil.virtual_memory().total / (1024 * 1024)
        except Exception:  # pragma: no cover
            return self._max_memory_mb

    def _fallback_available_memory_mb(self) -> float:
        limit = _read_cgroup_memory_limit_bytes()
        total = (limit or self._max_memory_mb * 1024 * 1024) / (1024 * 1024)
        return min(total, self._max_memory_mb)

    def cpu_count(self) -> int:
        return os.cpu_count() or 1

    def snapshot(self) -> ResourceSnapshot:
        available = self.available_memory_mb()
        return ResourceSnapshot(
            available_memory_mb=available,
            total_memory_mb=self.total_memory_mb(),
            cpu_count=self.cpu_count(),
            low_memory=available < self._low_memory_threshold_mb,
        )

    # --- Decision making ---------------------------------------------------

    def is_low_memory(self) -> bool:
        return self.available_memory_mb() < self._low_memory_threshold_mb

    def safe_concurrency(self) -> int:
        """Return a memory/CPU-aware concurrency level in ``[1, max]``."""
        if self.is_low_memory():
            return 1
        cpu = self.cpu_count()
        return max(1, min(self._max_concurrency, cpu))

    def require_memory(self, needed_mb: int) -> None:
        """Raise :class:`ResourceExhaustedError` if memory is too low to proceed."""
        if self.available_memory_mb() < needed_mb:
            logger.warning(
                "memory below required threshold",
                needed_mb=needed_mb,
                available_mb=round(self.available_memory_mb(), 1),
            )
            raise ResourceExhaustedError(
                "Insufficient memory to run this step; aborting to protect host",
                details={
                    "needed_mb": needed_mb,
                    "available_mb": round(self.available_memory_mb(), 1),
                },
            )

    def select_model(self, large: str, small: str, *, force_small: bool = False) -> str:
        """Pick a model variant based on available memory (CPU-friendly inference)."""
        if force_small or self.is_low_memory():
            return small
        return large
