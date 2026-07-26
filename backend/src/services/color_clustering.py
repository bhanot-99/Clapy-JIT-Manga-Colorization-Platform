"""src/services/color_clustering.py

Purpose: ColorPaletteClustering — reservoir-sampling KMeans wrapper that
         clusters preprocessed RGB frame tensors into a fixed-size dominant
         color palette. Callers still stream batches in, but pixels are
         reservoir-sampled into a bounded pool and clustered in a single
         KMeans fit, so an entire episode's frames never need to be held in
         memory at once.
PRD: F-1.8
Phase: P3.1

Note on the P12.3 rewrite: this previously used ``MiniBatchKMeans.partial_fit``
per batch. That is unsound for this workload — partial_fit's per-center
learning rate decays as 1/(samples seen), and DNAExtractor supplies millions
of pixels in the very first batch, so the first batch permanently determined
the palette and every later batch moved the centroids by a negligible amount.
On real Chainsaw Man footage this locked the palette onto episode 1's black
cold open and produced eight near-identical near-black centroids that
``validate_centroids`` could not detect as wrong. Reservoir sampling gives
every pixel in the stream an equal chance of representation regardless of
arrival order, and the single full fit removes the ordering sensitivity.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray
from sklearn.cluster import KMeans

from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()

_DEFAULT_N_CLUSTERS = 8
_DEFAULT_BATCH_SIZE = 32
_DEFAULT_N_INIT = 10
_DEFAULT_RANDOM_STATE = 42
_DEFAULT_MAX_POOL_PIXELS = 1_000_000


@dataclass(frozen=True)
class ClusterSnapshot:
    """Immutable snapshot of clustering state at a point in time.

    Attributes:
        n_clusters:    Number of clusters configured.
        samples_seen:  Total pixel samples incorporated via ``fit_batch`` so far
                       (the whole stream, not just the retained pool).
        inertia:       Sklearn's within-cluster sum-of-squares for the fit over
                       the sampled pool.
        centroids_rgb: uint8 ndarray of shape (n_clusters, 3), values in [0, 255].
        cluster_sizes: Cluster index -> pixel count across the sampled pool
                       (see :meth:`ColorPaletteClustering.get_cluster_sizes`).
    """

    n_clusters: int
    samples_seen: int
    inertia: float
    centroids_rgb: NDArray[Any]
    cluster_sizes: dict[int, int]


class ColorPaletteClustering:
    """Dominant-color clustering over a reservoir-sampled pixel pool.

    Samples must arrive as ``(N, 3)`` float32 RGB pixel arrays in ``[0, 1]``,
    where *N* is the total number of pixels in the batch (frames flattened
    across height and width) — see
    :class:`~src.services.frame_preprocessor.FramePreprocessor` for producing
    the source frames. Clustering operates on individual pixels, not whole
    frames, so that cluster centers correspond to dominant *colors* rather
    than visually-similar images.

    Callers stream batches in one at a time via :meth:`fit_batch`, exactly as
    before, so a full episode never needs to be held in memory. Each batch is
    reservoir-sampled into a pool capped at *max_pool_pixels*; the KMeans fit
    itself happens lazily, once, the first time centroids are requested. This
    makes the palette independent of batch arrival order — see the module
    docstring for why the previous ``partial_fit`` approach was not.

    Args:
        n_clusters:       Number of dominant color clusters to find. Defaults to 8.
        batch_size:       Retained for backwards compatibility with existing
                          callers; not used to fit. (It was already inert:
                          ``MiniBatchKMeans.partial_fit`` ignores ``batch_size``
                          and treats each supplied array as a single batch.)
        n_init:           Number of k-means++ initializations to try. Defaults to 10.
        random_state:     Seed for deterministic centroid ordering and for
                          reservoir sampling. Defaults to 42.
        max_pool_pixels:  Upper bound on retained pixel samples. Defaults to
                          1,000,000 (~12 MB as float32), which is far more than
                          enough to resolve an 8-color palette while keeping the
                          single fit fast.

    Raises:
        ValidationError: If *n_clusters* < 1, *batch_size* < 1, or
                          *max_pool_pixels* < *n_clusters*.

    Example::

        clustering = ColorPaletteClustering(n_clusters=8)
        for pixel_batch in flattened_pixel_batches:  # each (N, 3)
            clustering.fit_batch(pixel_batch)
        centroids = clustering.get_centroids()  # (8, 3) uint8 RGB
    """

    def __init__(
        self,
        n_clusters: int = _DEFAULT_N_CLUSTERS,
        batch_size: int = _DEFAULT_BATCH_SIZE,
        n_init: int = _DEFAULT_N_INIT,
        random_state: int = _DEFAULT_RANDOM_STATE,
        max_pool_pixels: int = _DEFAULT_MAX_POOL_PIXELS,
    ) -> None:
        if n_clusters < 1:
            raise ValidationError(
                f"n_clusters must be >= 1, got {n_clusters}",
                detail={"n_clusters": n_clusters},
            )
        if batch_size < 1:
            raise ValidationError(
                f"batch_size must be >= 1, got {batch_size}",
                detail={"batch_size": batch_size},
            )
        if max_pool_pixels < n_clusters:
            raise ValidationError(
                f"max_pool_pixels ({max_pool_pixels}) must be >= n_clusters ({n_clusters})",
                detail={"max_pool_pixels": max_pool_pixels, "n_clusters": n_clusters},
            )

        self._n_clusters = n_clusters
        self._batch_size = batch_size
        self._n_init = n_init
        self._random_state = random_state
        self._max_pool_pixels = max_pool_pixels
        self._reset_state()

        logger.debug(
            "color_palette_clustering_init",
            n_clusters=n_clusters,
            batch_size=batch_size,
            n_init=n_init,
            random_state=random_state,
            max_pool_pixels=max_pool_pixels,
        )

    def _reset_state(self) -> None:
        """Clear the sampled pool, the cached fit, and all counters."""
        self._pool: NDArray[Any] = np.empty((0, 3), dtype=np.float32)
        self._sample_count = 0
        self._rng = np.random.default_rng(self._random_state)
        self._kmeans: KMeans | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def fit_batch(self, pixel_batch: NDArray[Any]) -> None:
        """Incorporate one batch of pixels into the reservoir-sampled pool.

        Does not fit immediately — the KMeans fit runs once, lazily, when
        centroids are first requested. This keeps the palette independent of
        the order batches arrive in.

        Args:
            pixel_batch: float32 ndarray of shape (N, 3), values in [0, 1],
                         where N is the number of pixel samples. Typically
                         produced by reshaping stacked
                         ``PreprocessedFrame.rgb_float32`` tensors to (-1, 3).

        Raises:
            ValidationError: If *pixel_batch* is empty, not 2-D, or does not
                              have exactly 3 (RGB) feature columns.
        """
        self._validate_batch(pixel_batch)

        self._reservoir_add(np.asarray(pixel_batch, dtype=np.float32))
        # Any previously cached fit is stale now that the pool has changed.
        self._kmeans = None

        logger.info(
            "cluster_batch_sampled",
            batch_size=pixel_batch.shape[0],
            total_samples=self._sample_count,
            pool_size=int(self._pool.shape[0]),
            n_clusters=self._n_clusters,
        )

    def get_centroids(self) -> NDArray[Any]:
        """Return cluster centers denormalised to uint8 RGB.

        Returns:
            ndarray of shape (n_clusters, 3), dtype uint8, values in [0, 255].

        Raises:
            ServiceError: If called before any batch has been fitted, or if
                          the fitted centroids contain NaN values.
        """
        self._require_fitted()
        centroids: NDArray[Any] = self._ensure_fit().cluster_centers_

        if np.isnan(centroids).any():
            raise ServiceError(
                "Cluster centroids contain NaN values",
                detail={"n_clusters": self._n_clusters, "samples_seen": self._sample_count},
            )

        return np.clip(centroids * 255.0, 0, 255).astype(np.uint8)

    def get_cluster_sizes(self) -> dict[int, int]:
        """Return the cluster distribution across the sampled pixel pool.

        Note:
            This now reflects the whole stream (as represented by the
            reservoir-sampled pool), not just the most recent batch. Under the
            previous ``partial_fit`` implementation only the last batch's
            labels survived, so this figure was not comparable across runs.

        Returns:
            Mapping of cluster index -> pixel count across the sampled pool.

        Raises:
            ServiceError: If called before any batch has been fitted.
        """
        self._require_fitted()
        labels = self._ensure_fit().labels_
        unique, counts = np.unique(labels, return_counts=True)
        return {int(u): int(c) for u, c in zip(unique, counts, strict=True)}

    def snapshot(self) -> ClusterSnapshot:
        """Capture the current clustering state as an immutable snapshot.

        Returns:
            A :class:`ClusterSnapshot` with centroids, sizes, and metadata.

        Raises:
            ServiceError: If called before any batch has been fitted.
        """
        self._require_fitted()
        return ClusterSnapshot(
            n_clusters=self._n_clusters,
            samples_seen=self._sample_count,
            inertia=round(float(self._ensure_fit().inertia_), 4),
            centroids_rgb=self.get_centroids(),
            cluster_sizes=self.get_cluster_sizes(),
        )

    def reduce_clusters(self, new_n_clusters: int) -> None:
        """Rebuild the model with fewer clusters, discarding prior fit state.

        Used by :class:`~src.services.dna_extractor.DNAExtractor` under
        memory pressure. Discards the sampled pool along with the cluster
        count, restarting from scratch with a smaller palette — trading
        granularity for forward progress. (Retaining the pool would defeat
        the purpose, since the pool is what the memory guard is reacting to.)

        Args:
            new_n_clusters: The reduced cluster count. Must be >= 1 and
                             strictly less than the current cluster count.

        Raises:
            ValidationError: If *new_n_clusters* is not a valid reduction.
        """
        if new_n_clusters < 1 or new_n_clusters >= self._n_clusters:
            raise ValidationError(
                f"new_n_clusters must be >= 1 and < current ({self._n_clusters}), "
                f"got {new_n_clusters}",
                detail={"current": self._n_clusters, "requested": new_n_clusters},
            )

        logger.warning(
            "cluster_count_reduced",
            previous=self._n_clusters,
            new=new_n_clusters,
            samples_seen_before_reset=self._sample_count,
        )

        self._n_clusters = new_n_clusters
        self._reset_state()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def n_clusters(self) -> int:
        """Current configured cluster count.

        Returns:
            The number of clusters.
        """
        return self._n_clusters

    @property
    def sample_count(self) -> int:
        """Total pixel samples incorporated across all ``fit_batch`` calls since the last reset.

        Returns:
            Cumulative pixel sample count.
        """
        return self._sample_count

    @property
    def is_fitted(self) -> bool:
        """Whether at least one batch has been fitted.

        Returns:
            True if ``fit_batch`` has been called at least once successfully.
        """
        return self._sample_count > 0

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _reservoir_add(self, pixels: NDArray[Any]) -> None:
        """Fold *pixels* into the bounded pool via reservoir sampling.

        Implements the standard Algorithm R, vectorised: while the pool has
        room it fills directly; thereafter each incoming pixel (the n-th of
        the stream overall) replaces a uniformly-chosen pool slot with
        probability ``max_pool_pixels / n``. Every pixel in the stream
        therefore ends up equally likely to be retained, independent of which
        batch it arrived in.

        Args:
            pixels: float32 ndarray of shape (N, 3).
        """
        cap = self._max_pool_pixels

        # Phase 1 — fill any remaining capacity directly.
        free = cap - self._pool.shape[0]
        if free > 0:
            take = min(free, pixels.shape[0])
            self._pool = np.concatenate([self._pool, pixels[:take]])
            self._sample_count += take
            pixels = pixels[take:]
            if pixels.shape[0] == 0:
                return

        # Phase 2 — probabilistic replacement for the remainder.
        incoming = pixels.shape[0]
        stream_positions = self._sample_count + np.arange(1, incoming + 1, dtype=np.int64)
        slots = (self._rng.random(incoming) * stream_positions).astype(np.int64)
        winners = slots < cap
        if winners.any():
            self._pool[slots[winners]] = pixels[winners]
        self._sample_count += incoming

    def _ensure_fit(self) -> KMeans:
        """Fit KMeans over the sampled pool, memoising the result.

        The fit is deliberately deferred until centroids are actually needed
        so that streaming in batches costs only sampling, and so the palette
        never depends on batch arrival order.

        Returns:
            The fitted estimator.

        Raises:
            ServiceError: If the pool holds fewer samples than *n_clusters*,
                           or the underlying sklearn fit fails.
        """
        if self._kmeans is not None:
            return self._kmeans

        if self._pool.shape[0] < self._n_clusters:
            raise ServiceError(
                f"Cannot fit {self._n_clusters} clusters from only "
                f"{self._pool.shape[0]} pooled pixel samples",
                detail={
                    "pool_size": int(self._pool.shape[0]),
                    "n_clusters": self._n_clusters,
                },
            )

        try:
            kmeans = KMeans(
                n_clusters=self._n_clusters,
                n_init=self._n_init,
                random_state=self._random_state,
            )
            kmeans.fit(self._pool)
        except ValueError as exc:
            raise ServiceError(
                f"KMeans fit failed: {exc}",
                detail={"pool_shape": self._pool.shape, "n_clusters": self._n_clusters},
            ) from exc

        logger.info(
            "cluster_pool_fitted",
            pool_size=int(self._pool.shape[0]),
            total_samples=self._sample_count,
            n_clusters=self._n_clusters,
            inertia=round(float(kmeans.inertia_), 4),
        )
        self._kmeans = kmeans
        return kmeans

    def _require_fitted(self) -> None:
        """Raise if no batch has been fitted yet.

        Raises:
            ServiceError: If ``fit_batch`` has never been called successfully.
        """
        if not self.is_fitted:
            raise ServiceError("ColorPaletteClustering has not been fitted yet.")

    def _validate_batch(self, pixel_batch: NDArray[Any]) -> None:
        """Validate that *pixel_batch* is usable for reservoir sampling.

        Args:
            pixel_batch: The array to validate.

        Raises:
            ValidationError: If the array is None, empty, not 2-D, or does
                              not have exactly 3 (RGB) feature columns.
        """
        if pixel_batch is None:
            raise ValidationError("pixel_batch is None")
        if not isinstance(pixel_batch, np.ndarray):
            raise ValidationError(
                f"pixel_batch must be a numpy ndarray, got {type(pixel_batch).__name__}",
                detail={"type": type(pixel_batch).__name__},
            )
        if pixel_batch.ndim != 2:
            raise ValidationError(
                f"pixel_batch must be 2-D (N, 3), got shape {pixel_batch.shape}",
                detail={"shape": pixel_batch.shape},
            )
        if pixel_batch.shape[0] < 1:
            raise ValidationError(
                "pixel_batch must contain at least one pixel sample",
                detail={"shape": pixel_batch.shape},
            )
        if pixel_batch.shape[1] != 3:
            raise ValidationError(
                f"pixel_batch feature dim must be exactly 3 (RGB), got {pixel_batch.shape[1]}",
                detail={"shape": pixel_batch.shape},
            )
