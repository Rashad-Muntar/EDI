from __future__ import annotations

import os
import tempfile
import uuid
from collections.abc import AsyncIterable, Callable
from pathlib import Path
from typing import BinaryIO, Protocol

from starlette.concurrency import run_in_threadpool

from app.core.errors import AppError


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
