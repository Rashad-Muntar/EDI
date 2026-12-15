from typing import BinaryIO, Protocol


class DocumentStorage(Protocol):
    """
    Contract for storing and managing original documents.
    """

    def store(
        self,
        file: BinaryIO,
        filename: str,
    ) -> str:
        """Store a document and return its storage key."""
        ...

    def open(self, storage_key: str) -> BinaryIO:
        """Open a stored document for reading."""
        ...

    def delete(self, storage_key: str) -> None:
        """Delete a stored document."""
        ...

    def exists(self, storage_key: str) -> bool:
        """Check whether a stored document exists."""
        ...