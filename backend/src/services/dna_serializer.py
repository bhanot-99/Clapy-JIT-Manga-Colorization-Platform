"""src/services/dna_serializer.py

Purpose: DNASerializer — converts a DNAExtractionResult into a validated
         Pydantic DNAMetadata model and serializes it to JSON — the
         "style_vector.json" artifact referenced throughout Architecture.md.
PRD: F-1.9
Phase: P3.3
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import structlog
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic import ValidationError as PydanticValidationError

from src.services.dna_extractor import DNAExtractionResult
from src.utils.exceptions import ServiceError, ValidationError

logger = structlog.get_logger()

_HEX_PATTERN = re.compile(r"^#[0-9a-f]{6}$")


class DominantColor(BaseModel):
    """One dominant color cluster in an anime's Visual DNA.

    Attributes:
        hex_code:       Lowercase "#rrggbb" hex string.
        rgb:            (r, g, b) tuple, each channel in [0, 255].
        cluster_size:   Pixel count assigned to this cluster (see the
                        cumulative-vs-last-batch caveat on
                        ``ColorPaletteClustering.get_cluster_sizes``).
        dominance_rank: 1-based rank by cluster_size, descending (1 = most dominant).
    """

    model_config = ConfigDict(frozen=True)

    hex_code: str
    rgb: tuple[int, int, int]
    cluster_size: int = Field(ge=0)
    dominance_rank: int = Field(ge=1)

    @field_validator("hex_code")
    @classmethod
    def _validate_hex(cls, v: str) -> str:
        """Ensure *v* matches the "#rrggbb" pattern.

        Args:
            v: The candidate hex string.

        Returns:
            The validated hex string, unchanged.

        Raises:
            ValueError: If *v* does not match "#rrggbb" (lowercase).
        """
        if not _HEX_PATTERN.match(v):
            raise ValueError(f"hex_code must match #rrggbb, got {v!r}")
        return v

    @field_validator("rgb")
    @classmethod
    def _validate_rgb_bounds(cls, v: tuple[int, int, int]) -> tuple[int, int, int]:
        """Ensure every channel of *v* is within [0, 255].

        Args:
            v: The candidate (r, g, b) tuple.

        Returns:
            The validated tuple, unchanged.

        Raises:
            ValueError: If any channel is out of [0, 255].
        """
        if any(c < 0 or c > 255 for c in v):
            raise ValueError(f"rgb channel out of [0, 255] range: {v}")
        return v


class DNAMetadata(BaseModel):
    """Validated, serializable Visual DNA record for one anime series.

    This is the schema persisted as ``style_vector.json`` and mirrored into
    ``AnimeDNA.centroids_json`` by
    :class:`~src.services.dna_persistence.DNAPersistence`.

    Attributes:
        anime_id:             Identifier of the anime series (label only).
        dominant_colors:      Ordered list of DominantColor clusters.
        n_clusters:           Cluster count actually used to produce this DNA.
        requested_clusters:   Cluster count originally requested (may differ
                              from n_clusters if the OOM guard reduced it).
        total_frames:         Total frames incorporated into this DNA.
        memory_reduced:       Whether the OOM guard fired during extraction.
        extraction_version:   Version tag of the extractor implementation.
        extraction_timestamp: ISO-8601 UTC timestamp of when this DNA was produced.
        model_name:           Fixed identifier of the clustering algorithm used.
    """

    model_config = ConfigDict(frozen=True)

    anime_id: str
    dominant_colors: list[DominantColor]
    n_clusters: int = Field(ge=1)
    requested_clusters: int = Field(ge=1)
    total_frames: int = Field(ge=0)
    memory_reduced: bool
    extraction_version: str = "v1"
    extraction_timestamp: str
    # Bumped in P12.3: clustering moved off MiniBatchKMeans.partial_fit (whose
    # decaying learning rate let the first batch fix the palette) to reservoir
    # sampling into a bounded pool plus a single full KMeans fit. Palettes
    # tagged "minibatchkmeans-v1" were produced by the defective path and are
    # not comparable to ones tagged below.
    model_name: str = "reservoir-kmeans-v2"

    @field_validator("dominant_colors")
    @classmethod
    def _validate_non_empty(cls, v: list[DominantColor]) -> list[DominantColor]:
        """Ensure at least one dominant color is present.

        Args:
            v: The candidate list of colors.

        Returns:
            The validated list, unchanged.

        Raises:
            ValueError: If *v* is empty.
        """
        if not v:
            raise ValueError("dominant_colors must not be empty")
        return v


class DNASerializer:
    """Convert raw extraction results into validated, persistable DNA metadata."""

    @staticmethod
    def serialize(result: DNAExtractionResult) -> DNAMetadata:
        """Build a validated :class:`DNAMetadata` from a raw extraction result.

        Ranks dominant colors by descending cluster size (largest = rank 1),
        using whatever cluster-size distribution the result carries (see the
        cumulative-vs-last-batch caveat documented on
        ``ColorPaletteClustering.get_cluster_sizes``).

        Args:
            result: The raw output of ``DNAExtractor.extract``.

        Returns:
            A validated :class:`DNAMetadata` instance.

        Raises:
            ValidationError: If *result* contains invalid centroid data
                              (malformed hex, out-of-range RGB, or is empty).
        """
        try:
            ranked = sorted(
                enumerate(result.dominant_colors_hex),
                key=lambda pair: result.cluster_sizes.get(pair[0], 0),
                reverse=True,
            )

            colors = [
                DominantColor(
                    hex_code=hex_code,
                    rgb=DNASerializer._hex_to_rgb(hex_code),
                    cluster_size=result.cluster_sizes.get(cluster_idx, 0),
                    dominance_rank=rank,
                )
                for rank, (cluster_idx, hex_code) in enumerate(ranked, start=1)
            ]

            metadata = DNAMetadata(
                anime_id=result.anime_id,
                dominant_colors=colors,
                n_clusters=result.n_clusters,
                requested_clusters=result.requested_clusters,
                total_frames=result.total_frames,
                memory_reduced=result.memory_reduced,
                extraction_version=result.extraction_version,
                extraction_timestamp=datetime.now(timezone.utc).isoformat(),
            )

            logger.info(
                "dna_serialized",
                anime_id=result.anime_id,
                color_count=len(colors),
                n_clusters=result.n_clusters,
            )
            return metadata

        except PydanticValidationError as exc:
            raise ValidationError(
                f"DNA serialization failed for anime {result.anime_id}: {exc}",
                detail={"anime_id": result.anime_id},
            ) from exc

    @staticmethod
    def to_json(metadata: DNAMetadata, indent: int = 2) -> str:
        """Serialize a :class:`DNAMetadata` to a JSON string.

        Args:
            metadata: The validated metadata to serialize.
            indent:   JSON indentation level. Defaults to 2.

        Returns:
            A JSON-formatted string.
        """
        return metadata.model_dump_json(indent=indent)

    @staticmethod
    def write_to_file(metadata: DNAMetadata, output_path: str) -> str:
        """Serialize a :class:`DNAMetadata` and write it to disk.

        Args:
            metadata:    The validated metadata to serialize.
            output_path: Destination file path (parent dirs created as needed).

        Returns:
            The path written to, as a string.

        Raises:
            ServiceError: If the file cannot be written.
        """
        path = Path(output_path)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(DNASerializer.to_json(metadata), encoding="utf-8")
            logger.info(
                "dna_style_vector_written",
                path=str(path),
                anime_id=metadata.anime_id,
            )
            return str(path)
        except OSError as exc:
            raise ServiceError(
                f"Failed to write style_vector.json: {output_path}",
                detail={"error": str(exc)},
            ) from exc

    @staticmethod
    def _hex_to_rgb(hex_code: str) -> tuple[int, int, int]:
        """Convert a "#rrggbb" hex string into an (r, g, b) tuple.

        Args:
            hex_code: A "#rrggbb" string (case-insensitive).

        Returns:
            Tuple of three ints, each in [0, 255].
        """
        h = hex_code.lstrip("#")
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
