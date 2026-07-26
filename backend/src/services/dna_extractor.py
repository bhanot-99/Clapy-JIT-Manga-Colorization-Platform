"""src/services/dna_extractor.py

Purpose: DNAExtractor — orchestrates the offline Visual DNA extraction
         pipeline for one anime series: takes batches of raw BGR frames,
         preprocesses them, and incrementally clusters their dominant
         colors via ColorPaletteClustering. Guards against OOM by halving
         the cluster count if resident memory crosses a configurable
         threshold (default 8 GB, per PRD F-1.8).
PRD: F-1.8
Phase: P3.2
"""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np
import psutil
import structlog
from numpy.typing import NDArray

from src.config.settings import get_settings
from src.services.centroid_validator import validate_centroids
from src.services.color_clustering import ColorPaletteClustering
from src.services.frame_preprocessor import FramePreprocessor
from src.utils.exceptions import DNAExtractionError, ValidationError

logger = structlog.get_logger()

_DEFAULT_MEMORY_LIMIT_MB = 8192.0
_DEFAULT_MIN_CLUSTERS = 4


@dataclass
class DNAExtractionResult:
    """Final output of a completed DNA extraction run.

    Attributes:
        anime_id:            Identifier of the anime series (label only —
                              not necessarily the DB UUID; persistence layers
                              resolve the real FK separately).
        n_clusters:          Final number of clusters used (may be lower than
                              requested if memory pressure forced a reduction).
        requested_clusters:  The cluster count originally requested.
        total_frames:        Total frames incorporated across all batches.
        dominant_colors_hex: List of "#rrggbb" strings, ordered by cluster index.
        cluster_sizes:       Cluster index -> frame count, for the *last batch
                              only* (see ``ColorPaletteClustering.get_cluster_sizes``).
        memory_reduced:      Whether the OOM guard triggered a cluster-count reduction.
        peak_memory_mb:      Peak RSS observed during the run.
        duration_seconds:    Wall-clock time for the whole extraction.
        extraction_version:  Version tag of this extractor implementation.
    """

    anime_id: str
    n_clusters: int
    requested_clusters: int
    total_frames: int
    dominant_colors_hex: list[str]
    cluster_sizes: dict[int, int]
    memory_reduced: bool
    peak_memory_mb: float
    duration_seconds: float
    extraction_version: str = "v1"


class DNAExtractor:
    """Extract a Visual DNA color palette from batches of raw video frames.

    Wraps :class:`~src.services.frame_preprocessor.FramePreprocessor` and
    :class:`~src.services.color_clustering.ColorPaletteClustering` into a
    single streaming pipeline with a memory guard: if resident memory
    crosses *memory_limit_mb*, the cluster count is halved (down to
    *min_clusters*) and clustering restarts from scratch on the next batch —
    trading palette granularity for a guaranteed-completed run.

    Args:
        anime_id:        Identifier of the anime series being processed
                          (used only for logging/result labeling).
        n_clusters:      Initial number of dominant-color clusters. Defaults to
                         ``settings.dna_n_clusters`` when not given.
        memory_limit_mb: RSS threshold in MB that triggers cluster reduction.
                         Defaults to 8192 (8 GB), per PRD F-1.8.
        min_clusters:    Floor below which clusters will not be reduced further.
                         Defaults to 4.

    Raises:
        ValidationError: If *n_clusters* < *min_clusters* or *min_clusters* < 1.

    Example::

        extractor = DNAExtractor(anime_id="bluelock-01")
        result = extractor.extract(preprocessed_frame_batches)
        print(result.dominant_colors_hex)
    """

    def __init__(
        self,
        anime_id: str,
        n_clusters: int | None = None,
        memory_limit_mb: float = _DEFAULT_MEMORY_LIMIT_MB,
        min_clusters: int = _DEFAULT_MIN_CLUSTERS,
    ) -> None:
        if n_clusters is None:
            n_clusters = get_settings().dna_n_clusters
        if min_clusters < 1:
            raise ValidationError(
                f"min_clusters must be >= 1, got {min_clusters}",
                detail={"min_clusters": min_clusters},
            )
        if n_clusters < min_clusters:
            raise ValidationError(
                f"n_clusters ({n_clusters}) must be >= min_clusters ({min_clusters})",
                detail={"n_clusters": n_clusters, "min_clusters": min_clusters},
            )

        self._anime_id = anime_id
        self._requested_clusters = n_clusters
        self._memory_limit_mb = memory_limit_mb
        self._min_clusters = min_clusters

        self._preprocessor = FramePreprocessor()
        self._clustering = ColorPaletteClustering(n_clusters=n_clusters)
        self._process = psutil.Process()
        self._memory_reduced = False
        self._total_frames = 0
        self._log = logger.bind(service="DNAExtractor", anime_id=anime_id)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def extract(
        self,
        frame_batches: Iterable[list[tuple[int, NDArray[Any]]]],
    ) -> DNAExtractionResult:
        """Run the full extraction pipeline over a stream of raw frame batches.

        Args:
            frame_batches: Iterable of batches, each a list of
                           ``(frame_index, bgr_ndarray)`` tuples — the same
                           shape produced by ``BatchCollector.load_batch``.

        Returns:
            A :class:`DNAExtractionResult` with the final color palette.

        Raises:
            DNAExtractionError: If preprocessing or clustering fails, or if
                                 *frame_batches* yields no batches at all.
        """
        self._log.info(
            "dna_extraction_started",
            n_clusters=self._requested_clusters,
            memory_limit_mb=self._memory_limit_mb,
        )

        start_time = time.monotonic()
        peak_memory_mb = 0.0
        batch_num = 0

        try:
            for raw_batch in frame_batches:
                batch_num += 1
                peak_memory_mb = max(peak_memory_mb, self._current_memory_mb())
                self._guard_memory(peak_memory_mb)

                flattened = self._prepare_batch(raw_batch)
                self._clustering.fit_batch(flattened)
                self._total_frames += len(raw_batch)

                self._log.info(
                    "dna_batch_processed",
                    batch_num=batch_num,
                    batch_frames=len(raw_batch),
                    total_frames=self._total_frames,
                    total_pixel_samples=self._clustering.sample_count,
                    memory_mb=round(peak_memory_mb, 1),
                    n_clusters=self._clustering.n_clusters,
                )

            result = self._build_result(peak_memory_mb, time.monotonic() - start_time)

            self._log.info(
                "dna_extraction_completed",
                total_frames=result.total_frames,
                n_clusters=result.n_clusters,
                memory_reduced=result.memory_reduced,
                peak_memory_mb=result.peak_memory_mb,
                duration_seconds=result.duration_seconds,
            )
            return result

        except (ValidationError, DNAExtractionError):
            raise
        except Exception as exc:
            self._log.error(
                "dna_extraction_failed",
                batch_num=batch_num,
                error=str(exc),
                error_type=type(exc).__name__,
                exc_info=True,
            )
            raise DNAExtractionError(
                f"DNA extraction failed for anime {self._anime_id} at batch {batch_num}: {exc}",
                detail={"anime_id": self._anime_id, "batch_num": batch_num},
            ) from exc

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def memory_reduced(self) -> bool:
        """Whether the OOM guard has fired at least once during this run.

        Returns:
            True if cluster count was reduced due to memory pressure.
        """
        return self._memory_reduced

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _prepare_batch(self, raw_batch: list[tuple[int, NDArray[Any]]]) -> NDArray[Any]:
        """Preprocess a raw frame batch and flatten it to individual RGB pixels.

        Args:
            raw_batch: List of (frame_index, BGR ndarray) tuples.

        Returns:
            float32 ndarray of shape (N*H*W, 3) — one row per pixel across
            all frames in the batch — ready for
            :meth:`ColorPaletteClustering.fit_batch`. Clustering must operate
            on individual pixels, not whole flattened frames, to produce a
            dominant *color* palette rather than clusters of visually
            similar images.
        """
        preprocessed = self._preprocessor.process_batch(raw_batch)
        stacked = np.stack([p.rgb_float32 for p in preprocessed])
        return stacked.reshape(-1, 3)

    def _current_memory_mb(self) -> float:
        """Return current RSS memory usage in MB, or 0.0 if unavailable.

        Returns:
            Resident set size in megabytes.
        """
        try:
            return float(self._process.memory_info().rss) / (1024 * 1024)
        except psutil.Error:
            return 0.0

    def _guard_memory(self, current_memory_mb: float) -> None:
        """Halve the cluster count if memory usage crosses the configured limit.

        Rebuilds the clustering model from scratch at the reduced cluster
        count — MiniBatchKMeans cannot change ``n_clusters`` in place, so any
        partial fit progress for the current model is discarded. This trades
        palette granularity for forward progress under memory pressure, per
        PRD F-1.8.

        Args:
            current_memory_mb: Latest observed RSS in MB.
        """
        if current_memory_mb <= self._memory_limit_mb:
            return
        if self._clustering.n_clusters <= self._min_clusters:
            return

        new_n_clusters = max(self._min_clusters, self._clustering.n_clusters // 2)
        self._log.warning(
            "dna_memory_limit_exceeded",
            memory_mb=round(current_memory_mb, 1),
            memory_limit_mb=self._memory_limit_mb,
            previous_clusters=self._clustering.n_clusters,
            new_clusters=new_n_clusters,
        )
        self._clustering.reduce_clusters(new_n_clusters)
        self._memory_reduced = True

    def _build_result(
        self,
        peak_memory_mb: float,
        duration_seconds: float,
    ) -> DNAExtractionResult:
        """Assemble the final :class:`DNAExtractionResult` from clustering state.

        Args:
            peak_memory_mb:   Highest RSS observed during the run.
            duration_seconds: Wall-clock duration of the run.

        Returns:
            A populated :class:`DNAExtractionResult`.

        Raises:
            DNAExtractionError: If no batches were ever successfully fitted,
                                 or the fitted centroids fail validation.
        """
        if not self._clustering.is_fitted:
            raise DNAExtractionError(
                f"No frames were clustered for anime {self._anime_id}; frame_batches was empty.",
                detail={"anime_id": self._anime_id},
            )

        centroids = self._clustering.get_centroids()
        try:
            validate_centroids(centroids, expected_clusters=self._clustering.n_clusters)
        except ValidationError as exc:
            raise DNAExtractionError(
                f"Centroid validation failed for anime {self._anime_id}: {exc}",
                detail={"anime_id": self._anime_id},
            ) from exc

        dominant_colors_hex = [f"#{r:02x}{g:02x}{b:02x}" for r, g, b in centroids]

        return DNAExtractionResult(
            anime_id=self._anime_id,
            n_clusters=self._clustering.n_clusters,
            requested_clusters=self._requested_clusters,
            total_frames=self._total_frames,
            dominant_colors_hex=dominant_colors_hex,
            cluster_sizes=self._clustering.get_cluster_sizes(),
            memory_reduced=self._memory_reduced,
            peak_memory_mb=round(peak_memory_mb, 1),
            duration_seconds=round(duration_seconds, 3),
        )
