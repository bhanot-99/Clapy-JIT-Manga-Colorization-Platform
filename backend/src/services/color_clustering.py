"""src/services/color_clustering.py

Purpose: ColorPaletteClustering — incremental MiniBatchKMeans wrapper that
         clusters preprocessed RGB frame tensors into a fixed-size dominant
         color palette. Fits in streaming batches so an entire episode's
         frames never need to be held in memory at once.
PRD: F-1.8
Phase: P3.1
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray
from sklearn.cluster import MiniBatchKMeans

from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()

_DEFAULT_N_CLUSTERS = 8
_DEFAULT_BATCH_SIZE = 32
_DEFAULT_N_INIT = 10
_DEFAULT_RANDOM_STATE = 42


@dataclass(frozen=True)
class ClusterSnapshot:
    """Immutable snapshot of clustering state at a point in time.

    Attributes:
        n_clusters:    Number of clusters configured.
        samples_seen:  Total pixel samples incorporated via ``fit_batch`` so far.
        inertia:       Sklearn's within-cluster sum-of-squares for the last
                       ``partial_fit`` call.
        centroids_rgb: uint8 ndarray of shape (n_clusters, 3), values in [0, 255].
        cluster_sizes: Cluster index -> pixel count, for the *last fitted
                       batch only* (see :meth:`ColorPaletteClustering.get_cluster_sizes`).
    """

    n_clusters: int
    samples_seen: int
    inertia: float
    centroids_rgb: NDArray[Any]
    cluster_sizes: dict[int, int]


class ColorPaletteClustering:
    """Incremental dominant-color clustering via MiniBatchKMeans.

    Samples must arrive as ``(N, 3)`` float32 RGB pixel arrays in ``[0, 1]``,
    where *N* is the total number of pixels in the batch (frames flattened
    across height and width) — see
    :class:`~src.services.frame_preprocessor.FramePreprocessor` for producing
    the source frames. Clustering operates on individual pixels, not whole
    frames, so that cluster centers correspond to dominant *colors* rather
    than visually-similar images. Fitting is incremental (``partial_fit``),
    so a full episode never needs to be held in memory simultaneously;
    callers stream batches in one at a time via :meth:`fit_batch`.

    Args:
        n_clusters:   Number of dominant color clusters to find. Defaults to 8.
        batch_size:   Internal MiniBatchKMeans mini-batch size. Defaults to 32.
        n_init:       Number of k-means++ initializations to try. Defaults to 10.
        random_state: Seed for deterministic centroid ordering. Defaults to 42.

    Raises:
        ValidationError: If *n_clusters* < 1 or *batch_size* < 1.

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

        self._n_clusters = n_clusters
        self._batch_size = batch_size
        self._n_init = n_init
        self._random_state = random_state
        self._kmeans = self._build_kmeans(n_clusters)
        self._sample_count = 0

        logger.debug(
            "color_palette_clustering_init",
            n_clusters=n_clusters,
            batch_size=batch_size,
            n_init=n_init,
            random_state=random_state,
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def fit_batch(self, pixel_batch: NDArray[Any]) -> None:
        """Incrementally fit the clustering model on one batch of pixels.

        Args:
            pixel_batch: float32 ndarray of shape (N, 3), values in [0, 1],
                         where N is the number of pixel samples. Typically
                         produced by reshaping stacked
                         ``PreprocessedFrame.rgb_float32`` tensors to (-1, 3).

        Raises:
            ValidationError: If *pixel_batch* is empty, not 2-D, or does not
                              have exactly 3 (RGB) feature columns.
            ServiceError:    If the underlying sklearn fit call fails (e.g.
                              fewer samples in the batch than *n_clusters*).
        """
        self._validate_batch(pixel_batch)

        try:
            self._kmeans.partial_fit(pixel_batch)
            self._sample_count += pixel_batch.shape[0]

            logger.info(
                "cluster_batch_fitted",
                batch_size=pixel_batch.shape[0],
                total_samples=self._sample_count,
                n_clusters=self._n_clusters,
                inertia=round(float(self._kmeans.inertia_), 4),
            )
        except ValueError as exc:
            raise ServiceError(
                f"MiniBatchKMeans partial_fit failed: {exc}",
                detail={"batch_shape": pixel_batch.shape, "n_clusters": self._n_clusters},
            ) from exc

    def get_centroids(self) -> NDArray[Any]:
        """Return cluster centers denormalised to uint8 RGB.

        Returns:
            ndarray of shape (n_clusters, 3), dtype uint8, values in [0, 255].

        Raises:
            ServiceError: If called before any batch has been fitted, or if
                          the fitted centroids contain NaN values.
        """
        self._require_fitted()
        centroids: NDArray[Any] = self._kmeans.cluster_centers_

        if np.isnan(centroids).any():
            raise ServiceError(
                "Cluster centroids contain NaN values",
                detail={"n_clusters": self._n_clusters, "samples_seen": self._sample_count},
            )

        return np.clip(centroids * 255.0, 0, 255).astype(np.uint8)

    def get_cluster_sizes(self) -> dict[int, int]:
        """Return the cluster distribution for the most recently fitted batch.

        Note:
            ``MiniBatchKMeans.partial_fit`` only retains labels for the batch
            it was last called with — it does not accumulate label history
            across calls. This method therefore reflects the *last* batch's
            distribution, not the cumulative distribution across the whole run.

        Returns:
            Mapping of cluster index -> pixel count in the last ``fit_batch`` call.

        Raises:
            ServiceError: If called before any batch has been fitted.
        """
        self._require_fitted()
        labels = self._kmeans.labels_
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
            inertia=round(float(self._kmeans.inertia_), 4),
            centroids_rgb=self.get_centroids(),
            cluster_sizes=self.get_cluster_sizes(),
        )

    def reduce_clusters(self, new_n_clusters: int) -> None:
        """Rebuild the model with fewer clusters, discarding prior fit state.

        Used by :class:`~src.services.dna_extractor.DNAExtractor` under
        memory pressure. MiniBatchKMeans cannot change ``n_clusters`` on an
        already-fitted estimator, so this restarts clustering from scratch
        with a smaller cluster count — trading palette granularity for
        forward progress.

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
        self._kmeans = self._build_kmeans(new_n_clusters)
        self._sample_count = 0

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

    def _build_kmeans(self, n_clusters: int) -> MiniBatchKMeans:
        """Construct a fresh MiniBatchKMeans instance with configured hyperparameters.

        Args:
            n_clusters: Number of clusters for the new instance.

        Returns:
            A configured, unfitted MiniBatchKMeans estimator.
        """
        return MiniBatchKMeans(
            n_clusters=n_clusters,
            batch_size=self._batch_size,
            n_init=self._n_init,
            random_state=self._random_state,
        )

    def _require_fitted(self) -> None:
        """Raise if no batch has been fitted yet.

        Raises:
            ServiceError: If ``fit_batch`` has never been called successfully.
        """
        if not self.is_fitted:
            raise ServiceError("ColorPaletteClustering has not been fitted yet.")

    def _validate_batch(self, pixel_batch: NDArray[Any]) -> None:
        """Validate that *pixel_batch* is usable for ``partial_fit``.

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
