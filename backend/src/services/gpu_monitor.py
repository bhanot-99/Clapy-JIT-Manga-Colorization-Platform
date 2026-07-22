"""src/services/gpu_monitor.py

Purpose: GPUMonitor — samples PyTorch's CUDA memory allocator into two
         Prometheus gauges (``gpu_memory_used_bytes``,
         ``gpu_memory_reserved_bytes``, per Architecture.md §9) and
         classifies current utilization against the warning (85%) and
         critical (95%) thresholds from PRD F-2.3. Crossing a threshold
         emits a ``gpu_alert`` structured log event — one of the audit
         event types enumerated in PRD F-1.5. Also exposes a manual
         ``empty_cache()`` escape hatch for recovery after a GPU alert.
PRD: F-2.3
Phase: P4.2
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import structlog
import torch
from prometheus_client import Gauge

from src.config.settings import get_settings

logger = structlog.get_logger()

GPU_MEMORY_USED_BYTES = Gauge(
    "gpu_memory_used_bytes",
    "GPU memory currently allocated by PyTorch's CUDA allocator, in bytes.",
)
GPU_MEMORY_RESERVED_BYTES = Gauge(
    "gpu_memory_reserved_bytes",
    "GPU memory reserved (cached) by PyTorch's CUDA allocator, in bytes.",
)


class GPUMemoryLevel(str, Enum):
    """Classification of current GPU memory utilization."""

    OK = "ok"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass(frozen=True)
class GPUMemoryStatus:
    """A single point-in-time GPU memory reading.

    Attributes:
        device:          ``"cuda"`` or ``"cpu"`` (``"cpu"`` when no CUDA
                          device is visible — all byte fields are 0 and
                          level is always OK in that case).
        allocated_bytes: Bytes currently allocated by live tensors
                          (``torch.cuda.memory_allocated``).
        reserved_bytes:  Bytes reserved by the caching allocator, a
                          superset of allocated_bytes
                          (``torch.cuda.memory_reserved``).
        total_bytes:     Total device memory capacity used as the
                          denominator for utilization.
        utilization:     ``allocated_bytes / total_bytes``, in [0.0, 1.0].
        level:           Threshold classification of *utilization*.
    """

    device: str
    allocated_bytes: int
    reserved_bytes: int
    total_bytes: int
    utilization: float
    level: GPUMemoryLevel


class GPUMonitor:
    """Samples and classifies GPU memory pressure, backed by Prometheus gauges.

    Args:
        warning_threshold:  Utilization fraction at/above which
                             :class:`GPUMemoryLevel.WARNING` is reported.
                             Defaults to ``settings.gpu_memory_warning_threshold``.
        critical_threshold: Utilization fraction at/above which
                             :class:`GPUMemoryLevel.CRITICAL` is reported.
                             Defaults to ``settings.gpu_memory_critical_threshold``.
        device_index:       CUDA device ordinal to sample. Defaults to 0.

    Raises:
        ValueError: If *warning_threshold* >= *critical_threshold*.

    Example::

        monitor = GPUMonitor()
        status = monitor.sample()
        if status.level is GPUMemoryLevel.CRITICAL:
            monitor.empty_cache()
    """

    def __init__(
        self,
        warning_threshold: float | None = None,
        critical_threshold: float | None = None,
        device_index: int = 0,
    ) -> None:
        settings = get_settings()
        self._warning_threshold = (
            warning_threshold
            if warning_threshold is not None
            else settings.gpu_memory_warning_threshold
        )
        self._critical_threshold = (
            critical_threshold
            if critical_threshold is not None
            else settings.gpu_memory_critical_threshold
        )
        if self._warning_threshold >= self._critical_threshold:
            raise ValueError(
                "warning_threshold must be < critical_threshold, got "
                f"{self._warning_threshold} >= {self._critical_threshold}"
            )
        self._device_index = device_index
        self._fallback_total_bytes = int(settings.gpu_memory_limit_gb * (1024**3))
        self._log = logger.bind(service="GPUMonitor")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def sample(self) -> GPUMemoryStatus:
        """Take a fresh GPU memory reading and update the Prometheus gauges.

        Returns:
            A :class:`GPUMemoryStatus` for the current instant. If no CUDA
            device is visible, returns an all-zero, ``level=OK`` status
            rather than raising — GPU monitoring is observability, not a
            hard dependency (fail-open, per CLAUDE.md invariant #4).
        """
        if not torch.cuda.is_available():
            status = GPUMemoryStatus(
                device="cpu",
                allocated_bytes=0,
                reserved_bytes=0,
                total_bytes=0,
                utilization=0.0,
                level=GPUMemoryLevel.OK,
            )
            GPU_MEMORY_USED_BYTES.set(0)
            GPU_MEMORY_RESERVED_BYTES.set(0)
            return status

        allocated = torch.cuda.memory_allocated(self._device_index)
        reserved = torch.cuda.memory_reserved(self._device_index)
        total = self._device_total_bytes()
        utilization = (allocated / total) if total > 0 else 0.0
        level = self._classify(utilization, self._warning_threshold, self._critical_threshold)

        GPU_MEMORY_USED_BYTES.set(allocated)
        GPU_MEMORY_RESERVED_BYTES.set(reserved)

        status = GPUMemoryStatus(
            device="cuda",
            allocated_bytes=allocated,
            reserved_bytes=reserved,
            total_bytes=total,
            utilization=utilization,
            level=level,
        )

        if level is GPUMemoryLevel.CRITICAL:
            self._log.critical(
                "gpu_alert",
                level=level.value,
                utilization=round(utilization, 4),
                allocated_bytes=allocated,
                total_bytes=total,
            )
        elif level is GPUMemoryLevel.WARNING:
            self._log.warning(
                "gpu_alert",
                level=level.value,
                utilization=round(utilization, 4),
                allocated_bytes=allocated,
                total_bytes=total,
            )
        else:
            self._log.debug(
                "gpu_memory_sampled",
                utilization=round(utilization, 4),
                allocated_bytes=allocated,
            )

        return status

    def is_oom_risk(self) -> bool:
        """Convenience check for whether the current level is CRITICAL.

        Returns:
            True if the latest sample is at or above the critical threshold.
        """
        return self.sample().level is GPUMemoryLevel.CRITICAL

    def empty_cache(self) -> None:
        """Release cached (but unallocated) GPU memory back to the driver.

        A no-op on CPU-only environments. This is a manual escape hatch for
        recovery after a ``gpu_alert`` — it cannot free memory still held
        by live tensors, only the allocator's reserve.
        """
        if not torch.cuda.is_available():
            return
        torch.cuda.empty_cache()
        self._log.info("gpu_cache_emptied")

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _device_total_bytes(self) -> int:
        """Return total device memory capacity in bytes.

        Returns:
            ``torch.cuda.get_device_properties(...).total_memory`` if
            queryable, else the configured ``settings.gpu_memory_limit_gb``
            as a fallback estimate.
        """
        try:
            return int(torch.cuda.get_device_properties(self._device_index).total_memory)
        except (RuntimeError, AssertionError):
            return self._fallback_total_bytes

    @staticmethod
    def _classify(
        utilization: float,
        warning_threshold: float,
        critical_threshold: float,
    ) -> GPUMemoryLevel:
        """Classify *utilization* against the warning/critical thresholds.

        Pure function, factored out so threshold logic is unit-testable
        without a real CUDA device.

        Args:
            utilization:         Fraction in [0.0, 1.0].
            warning_threshold:   Warning cutoff.
            critical_threshold:  Critical cutoff.

        Returns:
            The matching :class:`GPUMemoryLevel`.
        """
        if utilization >= critical_threshold:
            return GPUMemoryLevel.CRITICAL
        if utilization >= warning_threshold:
            return GPUMemoryLevel.WARNING
        return GPUMemoryLevel.OK
