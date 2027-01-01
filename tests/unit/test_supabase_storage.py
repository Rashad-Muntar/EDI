import uuid

import httpx
import pytest

from app.modules.documents.storage import SupabaseOriginalFileStorage


async def test_private_storage_upload_open_remove(monkeypatch):
    key = uuid.uuid4()
    content = b"synthetic portfolio fixture"
    requests = []

    def respond(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, content=content)
        return httpx.Response(200, json={})

    adapter = SupabaseOriginalFileStorage(
        "https://project.supabase.co", "edi-originals", "sb_secret_test", 100
    )
    monkeypatch.setattr(adapter, "_client", lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(respond), headers=adapter.headers,
    ))

    async def upload():
        yield content

    def validate(file):
        assert file.read() == content

    assert await adapter.save(key, upload(), max_bytes=100, validate=validate) == len(content)
    with await adapter.open(key) as original:
        assert original.read() == content
    await adapter.remove(key)

    assert [(request.method, request.url.path) for request in requests] == [
        ("POST", f"/storage/v1/object/edi-originals/{key.hex}"),
        ("GET", f"/storage/v1/object/authenticated/edi-originals/{key.hex}"),
        ("DELETE", "/storage/v1/object/edi-originals"),
    ]
    assert all(request.headers["apikey"] == "sb_secret_test" for request in requests)
    assert requests[0].content == content


async def test_private_storage_sanitizes_provider_errors(monkeypatch):
    adapter = SupabaseOriginalFileStorage("https://project.supabase.co", "originals", "test", 100)
    transport = httpx.MockTransport(lambda _: httpx.Response(503, text="private provider detail"))
    monkeypatch.setattr(adapter, "_client", lambda: httpx.AsyncClient(transport=transport))
    with pytest.raises(OSError, match="Original-file download failed") as error:
        await adapter.open(uuid.uuid4())
    assert "private provider detail" not in str(error.value)
