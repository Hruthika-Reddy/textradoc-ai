"""What a search may see: who is asking, in which workspace, with which filters."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from app.db.models import FileType


@dataclass(frozen=True, slots=True)
class SearchScope:
    """Access and metadata filters, applied inside every retrieval SQL query."""

    workspace_id: uuid.UUID
    user_id: uuid.UUID
    document_ids: tuple[uuid.UUID, ...] = ()
    file_types: tuple[FileType, ...] = ()
    uploaded_from: datetime | None = None
    uploaded_to: datetime | None = None
