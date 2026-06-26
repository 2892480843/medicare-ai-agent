"""Object storage abstraction (架构 §2.1⑥ / P9) — report PDFs / 病历 大文件.

`ObjectStore` is the seam: `LocalObjectStore` (default, filesystem, zero infra)
or `S3ObjectStore` (optional, boto3). Business code depends on the protocol, so
local↔S3 is a config switch (OBJECT_STORE_BACKEND).
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.config import settings
from app.core.logger import logger


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str = ...) -> str: ...
    def get(self, key: str) -> bytes | None: ...
    def url(self, key: str) -> str: ...
    def exists(self, key: str) -> bool: ...


class LocalObjectStore:
    """Filesystem-backed store; objects served back via GET /api/v1/files/{key}."""

    def __init__(self, root: str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = key.replace("..", "_").lstrip("/")  # no path traversal
        p = self.root / safe
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self._path(key).write_bytes(data)
        return self.url(key)

    def get(self, key: str) -> bytes | None:
        p = self._path(key)
        return p.read_bytes() if p.exists() else None

    def url(self, key: str) -> str:
        return f"/api/v1/files/{key}"

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class S3ObjectStore:
    """S3 / S3-compatible (MinIO) store. boto3 imported lazily (optional dep)."""

    def __init__(
        self,
        bucket: str,
        endpoint: str | None = None,
        region: str | None = None,
        access_key: str | None = None,
        secret_key: str | None = None,
    ) -> None:
        import boto3  # optional
        from botocore.client import Config

        self.bucket = bucket
        self._s3 = boto3.client(
            "s3",
            endpoint_url=endpoint or None,
            region_name=region or None,
            aws_access_key_id=access_key or None,
            aws_secret_access_key=secret_key or None,
            config=Config(signature_version="s3v4"),
        )
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        import time

        last: Exception | None = None
        for attempt in range(5):  # tolerate MinIO startup lag
            try:
                self._s3.head_bucket(Bucket=self.bucket)
                return
            except Exception:
                pass
            try:
                self._s3.create_bucket(Bucket=self.bucket)
                logger.info(f"[object_store] created bucket {self.bucket}")
                return
            except Exception as e:
                last = e
                time.sleep(1)
        # total failure → raise so the factory falls back to local
        raise RuntimeError(f"cannot reach object store / ensure bucket: {last}")

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self._s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        return self.url(key)

    def get(self, key: str) -> bytes | None:
        try:
            return self._s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except Exception:
            return None

    def url(self, key: str) -> str:
        return f"s3://{self.bucket}/{key}"

    def exists(self, key: str) -> bool:
        try:
            self._s3.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False


_obj_store: ObjectStore | None = None


def get_object_store() -> ObjectStore:
    global _obj_store
    if _obj_store is None:
        backend = (settings.object_store_backend or "local").lower()
        if backend == "s3":
            try:
                _obj_store = S3ObjectStore(
                    settings.s3_bucket,
                    settings.s3_endpoint,
                    settings.s3_region,
                    settings.s3_access_key,
                    settings.s3_secret_key,
                )
                logger.info(f"[object_store] backend=s3 bucket={settings.s3_bucket}")
                return _obj_store
            except Exception as e:
                logger.warning(f"[object_store] s3 init failed ({e}); using local")
        _obj_store = LocalObjectStore(settings.object_store_path)
        logger.info(f"[object_store] backend=local path={settings.object_store_path}")
    return _obj_store
