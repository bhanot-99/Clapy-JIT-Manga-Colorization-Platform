"""src/services/s3_backup.py

Purpose: S3Backup — mirrors trained LoRA weight files to S3 for durable,
         off-instance storage, keyed by anime_id and DNA extraction version.
         Wraps the synchronous boto3 client in ``asyncio.to_thread`` so it
         fits the project's async call sites, protected by the standard
         retry decorator and circuit breaker (rules.md A13).
PRD: F-1.11
Phase: P3.7
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import boto3
import structlog
from botocore.exceptions import BotoCoreError, ClientError

from src.config.settings import get_settings
from src.utils.circuit_breaker import CircuitBreaker
from src.utils.exceptions import ExternalAPIError, ValidationError
from src.utils.retry import retry_with_backoff

logger = structlog.get_logger()

# Module-level circuit breaker — shared across all S3Backup instances in
# the same process. Rules: 3 failures in 60 s -> open for 5 min.
_s3_circuit_breaker = CircuitBreaker(
    name="s3",
    failure_threshold=3,
    window_seconds=60.0,
    recovery_timeout=300.0,
    expected_exceptions=(ExternalAPIError,),
)


@dataclass(frozen=True)
class S3UploadResult:
    """Result of a successful LoRA upload.

    Attributes:
        bucket:     Destination S3 bucket name.
        key:        Object key the file was written to.
        etag:       S3-assigned ETag of the uploaded object.
        size_bytes: Size of the uploaded file in bytes.
    """

    bucket: str
    key: str
    etag: str
    size_bytes: int


class S3Backup:
    """Mirrors LoRA weight files to S3, keyed by anime_id and version.

    Uses boto3's default credential chain (environment variables, IAM role,
    ``~/.aws/credentials``) unless explicit keys are set in settings.
    ``s3_endpoint_url`` may be overridden to target an S3-compatible
    backend (e.g. Cloudflare R2) without changing any calling code.

    Args:
        bucket: Target S3 bucket. Defaults to ``settings.s3_bucket``.
        prefix: Key prefix under which LoRA files are stored. Defaults to
                ``settings.s3_lora_prefix``.
        region: AWS region. Defaults to ``settings.s3_region``.

    Example::

        backup = S3Backup()
        result = await backup.upload_lora(
            anime_id="bluelock", version=3, local_path="./lora/bluelock-v3.safetensors"
        )
    """

    def __init__(
        self,
        bucket: str | None = None,
        prefix: str | None = None,
        region: str | None = None,
    ) -> None:
        settings = get_settings()
        self._bucket = bucket or settings.s3_bucket
        self._prefix = (prefix or settings.s3_lora_prefix).strip("/")
        self._region = region or settings.s3_region

        client_kwargs: dict[str, Any] = {"region_name": self._region}
        if settings.s3_access_key_id and settings.s3_secret_access_key:
            client_kwargs["aws_access_key_id"] = settings.s3_access_key_id
            client_kwargs["aws_secret_access_key"] = settings.s3_secret_access_key
        if settings.s3_endpoint_url:
            client_kwargs["endpoint_url"] = settings.s3_endpoint_url

        self._client = boto3.client("s3", **client_kwargs)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def upload_lora(self, anime_id: str, version: int, local_path: str) -> S3UploadResult:
        """Upload a LoRA weights file to S3.

        Args:
            anime_id:   Identifier of the anime series (used in the S3 key).
            version:    DNA extraction version this LoRA belongs to.
            local_path: Path to the local ``.safetensors`` file to upload.

        Returns:
            An :class:`S3UploadResult` describing the uploaded object.

        Raises:
            ValidationError:  If *anime_id* is empty, *version* < 1, or
                              *local_path* does not exist.
            ExternalAPIError: If the upload fails after retries.
        """
        if not anime_id or not anime_id.strip():
            raise ValidationError("anime_id must not be empty")
        if version < 1:
            raise ValidationError(
                f"version must be >= 1, got {version}", detail={"version": version}
            )

        path = Path(local_path)
        if not path.is_file():
            raise ValidationError(
                f"local_path does not exist: {local_path}",
                detail={"local_path": local_path},
            )

        key = self._build_key(anime_id, version, path.name)
        log = logger.bind(service="S3Backup", anime_id=anime_id, version=version, key=key)
        log.info("s3_upload_started", bucket=self._bucket, size_bytes=path.stat().st_size)

        result = await self._upload_with_retry(path, key)

        log.info("s3_upload_completed", etag=result.etag, size_bytes=result.size_bytes)
        return result

    async def download_lora(
        self,
        anime_id: str,
        version: int,
        filename: str,
        destination_path: str,
    ) -> str:
        """Download a previously uploaded LoRA file from S3.

        Args:
            anime_id:         Identifier of the anime series.
            version:          DNA extraction version to restore.
            filename:         Original filename uploaded via :meth:`upload_lora`.
            destination_path: Local path to write the downloaded file to.

        Returns:
            The *destination_path* the file was written to.

        Raises:
            ValidationError:  If *anime_id* is empty or *version* < 1.
            ExternalAPIError: If the download fails after retries (including
                              the object not existing).
        """
        if not anime_id or not anime_id.strip():
            raise ValidationError("anime_id must not be empty")
        if version < 1:
            raise ValidationError(
                f"version must be >= 1, got {version}", detail={"version": version}
            )

        key = self._build_key(anime_id, version, filename)
        log = logger.bind(service="S3Backup", anime_id=anime_id, version=version, key=key)
        log.info("s3_download_started", bucket=self._bucket)

        await self._download_with_retry(key, destination_path)

        log.info("s3_download_completed", destination_path=destination_path)
        return destination_path

    async def delete_lora(self, anime_id: str, version: int, filename: str) -> None:
        """Delete a LoRA object from S3 (e.g. cleanup after a failed re-extraction).

        Args:
            anime_id: Identifier of the anime series.
            version:  DNA extraction version to delete.
            filename: Original filename uploaded via :meth:`upload_lora`.

        Raises:
            ValidationError:  If *anime_id* is empty or *version* < 1.
            ExternalAPIError: If the delete fails after retries.
        """
        if not anime_id or not anime_id.strip():
            raise ValidationError("anime_id must not be empty")
        if version < 1:
            raise ValidationError(
                f"version must be >= 1, got {version}", detail={"version": version}
            )

        key = self._build_key(anime_id, version, filename)
        log = logger.bind(service="S3Backup", anime_id=anime_id, version=version, key=key)
        log.info("s3_delete_started", bucket=self._bucket)

        await self._delete_with_retry(key)

        log.info("s3_delete_completed")

    # ------------------------------------------------------------------
    # Private: retry-decorated network calls
    # ------------------------------------------------------------------

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=30.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError,),
    )
    async def _upload_with_retry(self, path: Path, key: str) -> S3UploadResult:
        """Inner uploader, wrapped by retry decorator and circuit breaker."""
        async with _s3_circuit_breaker:
            return await asyncio.to_thread(self._do_upload, path, key)

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=30.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError,),
    )
    async def _download_with_retry(self, key: str, destination_path: str) -> None:
        """Inner downloader, wrapped by retry decorator and circuit breaker."""
        async with _s3_circuit_breaker:
            await asyncio.to_thread(self._do_download, key, destination_path)

    @retry_with_backoff(
        max_retries=3,
        base_delay=2.0,
        max_delay=30.0,
        jitter=True,
        retryable_exceptions=(ExternalAPIError,),
    )
    async def _delete_with_retry(self, key: str) -> None:
        """Inner deleter, wrapped by retry decorator and circuit breaker."""
        async with _s3_circuit_breaker:
            await asyncio.to_thread(self._do_delete, key)

    # ------------------------------------------------------------------
    # Private: synchronous boto3 calls (run inside asyncio.to_thread)
    # ------------------------------------------------------------------

    def _do_upload(self, path: Path, key: str) -> S3UploadResult:
        """Execute the actual (synchronous) boto3 upload + HEAD call.

        Args:
            path: Local file path to upload.
            key:  Destination S3 object key.

        Returns:
            An :class:`S3UploadResult`.

        Raises:
            ExternalAPIError: On any boto3/botocore failure.
        """
        try:
            self._client.upload_file(str(path), self._bucket, key)
            head = self._client.head_object(Bucket=self._bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise ExternalAPIError(
                f"S3 upload failed: {exc}",
                detail={"bucket": self._bucket, "key": key},
            ) from exc

        return S3UploadResult(
            bucket=self._bucket,
            key=key,
            etag=str(head.get("ETag", "")).strip('"'),
            size_bytes=int(head.get("ContentLength", path.stat().st_size)),
        )

    def _do_download(self, key: str, destination_path: str) -> None:
        """Execute the actual (synchronous) boto3 download call.

        Args:
            key:              Source S3 object key.
            destination_path: Local path to write the file to.

        Raises:
            ExternalAPIError: On any boto3/botocore failure.
        """
        Path(destination_path).parent.mkdir(parents=True, exist_ok=True)
        try:
            self._client.download_file(self._bucket, key, destination_path)
        except (BotoCoreError, ClientError) as exc:
            raise ExternalAPIError(
                f"S3 download failed: {exc}",
                detail={"bucket": self._bucket, "key": key},
            ) from exc

    def _do_delete(self, key: str) -> None:
        """Execute the actual (synchronous) boto3 delete call.

        Args:
            key: S3 object key to delete.

        Raises:
            ExternalAPIError: On any boto3/botocore failure.
        """
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise ExternalAPIError(
                f"S3 delete failed: {exc}",
                detail={"bucket": self._bucket, "key": key},
            ) from exc

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _build_key(self, anime_id: str, version: int, filename: str) -> str:
        """Build the S3 object key for a given anime/version/file.

        Args:
            anime_id: Identifier of the anime series.
            version:  DNA extraction version.
            filename: Original filename.

        Returns:
            The full S3 object key, e.g. ``"lora/bluelock/v3/bluelock-v3.safetensors"``.
        """
        return f"{self._prefix}/{anime_id}/v{version}/{filename}"
