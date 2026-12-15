
from io import BytesIO

import pytest

from edi.infrastructure.storage.local_storage import LocalDocumentStorage


@pytest.fixture
def storage(tmp_path):
    return LocalDocumentStorage(tmp_path / "documents")


def test_store_document(storage):
    storage_key = storage.store(
        BytesIO(b"Hello document"),
        "policy.pdf",
    )

    assert storage.exists(storage_key)


def test_open_document(storage):
    original_content = b"Insurance policy content"

    storage_key = storage.store(
        BytesIO(original_content),
        "policy.pdf",
    )

    with storage.open(storage_key) as stored_file:
        assert stored_file.read() == original_content


def test_delete_document(storage):
    storage_key = storage.store(
        BytesIO(b"Document content"),
        "policy.pdf",
    )

    storage.delete(storage_key)

    assert not storage.exists(storage_key)


def test_storage_generates_unique_keys(storage):
    first_key = storage.store(BytesIO(b"First"), "policy.pdf")
    second_key = storage.store(BytesIO(b"Second"), "policy.pdf")

    assert first_key != second_key


def test_rejects_empty_filename(storage):
    with pytest.raises(ValueError):
        storage.store(BytesIO(b"Content"), "")


def test_rejects_path_traversal(storage):
    with pytest.raises(ValueError):
        storage.open("../../important.txt")
