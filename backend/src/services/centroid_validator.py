"""src/services/centroid_validator.py

Purpose: Standalone validation for cluster-centroid matrices — shape,
         expected cluster count, dtype-appropriate channel bounds, and
         NaN/Inf checks. Consolidates a single reusable checkpoint that
         pipeline stages call before centroids are serialized or persisted,
         so a malformed centroid matrix fails fast with a clear message
         instead of surfacing as a cryptic downstream crash.
PRD: F-1.9
Phase: P3.5
"""

from __future__ import annotations

from typing import Any

import numpy as np
import structlog
from numpy.typing import NDArray

from src.utils.exceptions import ValidationError

logger = structlog.get_logger()


def validate_centroids(
    centroids: NDArray[Any],
    expected_clusters: int,
    value_range: tuple[float, float] = (0.0, 255.0),
) -> None:
    """Validate a cluster-centroid matrix before downstream use.

    Args:
        centroids:         Candidate centroid array, expected shape
                            (expected_clusters, 3).
        expected_clusters: The number of cluster rows *centroids* must have.
        value_range:       Inclusive (low, high) bound each channel value
                            must fall within. Defaults to (0, 255) for
                            denormalised uint8 RGB centroids.

    Raises:
        ValidationError: If *centroids* is ``None``, not a numpy ndarray,
                          not 2-D with exactly 3 columns, doesn't have
                          *expected_clusters* rows, contains NaN/Inf, or has
                          any channel value outside *value_range*.
    """
    if centroids is None:
        raise ValidationError("centroids is None")
    if not isinstance(centroids, np.ndarray):
        raise ValidationError(
            f"centroids must be a numpy ndarray, got {type(centroids).__name__}",
            detail={"type": type(centroids).__name__},
        )
    if centroids.ndim != 2 or centroids.shape[1] != 3:
        raise ValidationError(
            f"centroids must have shape (n_clusters, 3), got {centroids.shape}",
            detail={"shape": centroids.shape},
        )
    if centroids.shape[0] != expected_clusters:
        raise ValidationError(
            f"centroids row count {centroids.shape[0]} does not match "
            f"expected_clusters {expected_clusters}",
            detail={"shape": centroids.shape, "expected_clusters": expected_clusters},
        )

    finite = np.isfinite(centroids.astype(np.float64, copy=False))
    if not finite.all():
        raise ValidationError(
            "centroids contain NaN or Inf values",
            detail={"shape": centroids.shape, "n_non_finite": int((~finite).sum())},
        )

    low, high = value_range
    if (centroids < low).any() or (centroids > high).any():
        raise ValidationError(
            f"centroids contain channel values outside [{low}, {high}]",
            detail={
                "shape": centroids.shape,
                "dtype": str(centroids.dtype),
                "min": float(centroids.min()),
                "max": float(centroids.max()),
            },
        )

    logger.debug(
        "centroids_validated",
        n_clusters=expected_clusters,
        dtype=str(centroids.dtype),
        value_range=value_range,
    )
