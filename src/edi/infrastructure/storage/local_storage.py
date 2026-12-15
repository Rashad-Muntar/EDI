
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4


class LocalDocumentStorage:
    """
    Stores original documents on the local filesystem.

    Documents are stored using generated storage keys rather
    than their original filenames.
    """

    def __init__(self, storage_directory: Path) -> None:
        self.storage_directory = storage_directory.resolve()
        self.storage_directory.mkdir(parents=True, exist_ok=True)

    def store(self, file: BinaryIO, filename: str) -> str:
        if not filename or not filename.strip():
            raise ValueError("Filename cannot be empty.")

        extension = Path(filename).suffix.lower()

        # Only retain a short, alphanumeric file extension.
        if extension and (
            len(extension) > 11
            or not extension[1:].isalnum()
        ):
            extension = ""

        storage_key = f"{uuid4().hex}{extension}"
        destination = self._resolve_path(storage_key)

        try:
            with destination.open("xb") as destination_file:
                while chunk := file.read(1024 * 1024):
                    destination_file.write(chunk)
        except Exception:
            destination.unlink(missing_ok=True)
            raise

        return storage_key

    def open(self, storage_key: str) -> BinaryIO:
        path = self._resolve_path(storage_key)

        if not path.is_file():
            raise FileNotFoundError(
                f"Stored document not found: {storage_key}"
            )

        return path.open("rb")

    def delete(self, storage_key: str) -> None:
        path = self._resolve_path(storage_key)

        if path.exists():
            if not path.is_file():
                raise ValueError("Storage key does not reference a file.")

            path.unlink()

    def exists(self, storage_key: str) -> bool:
        path = self._resolve_path(storage_key)
        return path.is_file()

    def _resolve_path(self, storage_key: str) -> Path:
        if (
            not storage_key
            or Path(storage_key).name != storage_key
            or "\\" in storage_key
            or "/" in storage_key
            or storage_key in {".", ".."}
        ):
            raise ValueError("Invalid storage key.")

        path = (self.storage_directory / storage_key).resolve()

        if not path.is_relative_to(self.storage_directory):
            raise ValueError("Invalid storage path.")

        return path
