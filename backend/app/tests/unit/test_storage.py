"""Local blob storage."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.core.errors import NotFoundError
from app.services.storage import LocalStorage, document_key


async def test_put_get_delete(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    key = document_key(uuid.uuid4(), uuid.uuid4(), ".pdf")
    await storage.put(key, b"%PDF-data", content_type="application/pdf")
    assert await storage.get(key) == b"%PDF-data"
    await storage.delete(key)
    with pytest.raises(NotFoundError):
        await storage.get(key)
    await storage.delete(key)  # deleting twice is fine


async def test_keys_cannot_escape_the_root(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path / "root")
    with pytest.raises(ValueError, match="key"):
        await storage.put("../outside.txt", b"x", content_type="text/plain")
