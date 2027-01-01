from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import AsyncIterable, Callable
from pathlib import Path
from typing import BinaryIO, Protocol, cast
from urllib.parse import quote

import httpx
from starlette.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.errors import AppError, DependencyUnavailableError


class OriginalFileStorage(Protocol):
    async def save(
        self,
        key: uuid.UUID,
        chunks: AsyncIterable[bytes],
        *,
        max_bytes: int,
        validate: Callable[[BinaryIO], None],
    ) -> int: ...

    async def open(self, key: uuid.UUID) -> BinaryIO: ...

    async def remove(self, key: uuid.UUID) -> None: ...


def _finish_file(file: BinaryIO, validate: Callable[[BinaryIO], None]) -> None:
    file.flush()
    file.seek(0)
    validate(file)
    os.fsync(file.fileno())


def _sync_directory(path: Path) -> None:
    if os.name != "nt":
        directory = os.open(path, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def _publish_file(temporary: Path, destination: Path) -> None:
    os.replace(temporary, destination)
    try:
        _sync_directory(destination.parent)
    except OSError:
        destination.unlink(missing_ok=True)
        raise


def _remove_file(path: Path) -> None:
    if not path.parent.is_dir():
        raise FileNotFoundError("Document storage directory is unavailable.")
    path.unlink(missing_ok=True)
    _sync_directory(path.parent)


class LocalOriginalFileStorage:
    def __init__(self, root: Path) -> None:
        self.root = root

    async def save(
        self,
        key: uuid.UUID,
        chunks: AsyncIterable[bytes],
        *,
        max_bytes: int,
        validate: Callable[[BinaryIO], None],
    ) -> int:
        await run_in_threadpool(self.root.mkdir, parents=True, exist_ok=True, mode=0o700)
        fd, name = await run_in_threadpool(tempfile.mkstemp, dir=self.root, prefix=".upload-")
        temporary = Path(name)
        size = 0
        try:
            with os.fdopen(fd, "w+b") as file:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > max_bytes:
                        raise AppError(
                            "The file exceeds the configured upload limit.",
                            code="DOCUMENT_TOO_LARGE",
                            status_code=413,
                        )
                    if chunk:
                        await run_in_threadpool(file.write, chunk)
                await run_in_threadpool(_finish_file, file, validate)
            await run_in_threadpool(_publish_file, temporary, self.root / key.hex)
        finally:
            await run_in_threadpool(temporary.unlink, missing_ok=True)
        return size

    async def open(self, key: uuid.UUID) -> BinaryIO:
        return await run_in_threadpool((self.root / key.hex).open, "rb")

    async def remove(self, key: uuid.UUID) -> None:
        await run_in_threadpool(_remove_file, self.root / key.hex)


class SupabaseOriginalFileStorage:
    def __init__(self, url: str, bucket: str, secret_key: str, max_bytes: int) -> None:
        self.url = url.rstrip("/") + "/storage/v1/object"
        self.bucket = quote(bucket, safe="")
        self.headers = {"apikey": secret_key}
        if secret_key.startswith("eyJ"):
            self.headers["Authorization"] = f"Bearer {secret_key}"
        self.max_bytes = max_bytes

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(headers=self.headers, timeout=httpx.Timeout(30, connect=5))

    async def save(
        self, key: uuid.UUID, chunks: AsyncIterable[bytes], *, max_bytes: int,
        validate: Callable[[BinaryIO], None],
    ) -> int:
        with tempfile.TemporaryFile(mode="w+b") as file:
            size = 0
            async for chunk in chunks:
                size += len(chunk)
                if size > max_bytes:
                    raise AppError(
                        "The file exceeds the configured upload limit.",
                        code="DOCUMENT_TOO_LARGE", status_code=413,
                    )
                await run_in_threadpool(file.write, chunk)
            await run_in_threadpool(file.seek, 0)
            await run_in_threadpool(validate, file)
            await run_in_threadpool(file.seek, 0)

            async def content() -> AsyncIterable[bytes]:
                while block := await run_in_threadpool(file.read, 64 * 1024):
                    yield block

            try:
                async with self._client() as client:
                    result = await client.post(
                        f"{self.url}/{self.bucket}/{key.hex}", content=content(),
                        headers={"Content-Type": "application/octet-stream",
                                 "Content-Length": str(size), "Cache-Control": "no-store"},
                    )
                    result.raise_for_status()
            except httpx.HTTPError:
                raise OSError("Original-file upload failed.") from None
        return size

    async def open(self, key: uuid.UUID) -> BinaryIO:
        # The download route or ingestion worker takes ownership on success.
        file = tempfile.TemporaryFile(mode="w+b")  # noqa: SIM115
        try:
            size = 0
            async with self._client() as client, client.stream(
                "GET", f"{self.url}/authenticated/{self.bucket}/{key.hex}"
            ) as response:
                if response.status_code == 404:
                    raise FileNotFoundError("Original file not found.")
                response.raise_for_status()
                async for block in response.aiter_bytes():
                    size += len(block)
                    if size > self.max_bytes:
                        raise OSError("Original file exceeds the configured storage limit.")
                    await run_in_threadpool(file.write, block)
            await run_in_threadpool(file.seek, 0)
            return cast(BinaryIO, file)
        except BaseException as exc:
            file.close()
            if isinstance(exc, httpx.HTTPError):
                raise OSError("Original-file download failed.") from None
            raise

    async def remove(self, key: uuid.UUID) -> None:
        try:
            async with self._client() as client:
                response = await client.request(
                    "DELETE", f"{self.url}/{self.bucket}", json={"prefixes": [key.hex]}
                )
                response.raise_for_status()
        except httpx.HTTPError:
            raise OSError("Original-file removal failed.") from None


def original_storage(settings: Settings) -> OriginalFileStorage:
    if settings.storage_backend == "local":
        return LocalOriginalFileStorage(Path(settings.local_storage_path))
    if (
        settings.storage_backend == "supabase" and settings.supabase_url
        and settings.supabase_url.scheme == "https" and settings.supabase_storage_bucket
        and settings.supabase_secret_key and settings.supabase_secret_key.get_secret_value().strip()
    ):
        return SupabaseOriginalFileStorage(
            str(settings.supabase_url), settings.supabase_storage_bucket,
            settings.supabase_secret_key.get_secret_value().strip(),
            25 * 1024 * 1024,
        )
    raise DependencyUnavailableError(
        "Original-file storage is unavailable.", code="DOCUMENT_STORAGE_UNAVAILABLE"
    )
