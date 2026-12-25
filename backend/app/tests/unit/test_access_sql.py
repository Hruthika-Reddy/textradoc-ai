"""Access control is part of the retrieval SQL itself."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.db.models import Chunk, Document, FileType
from app.repositories.chunks import access_conditions, document_access_conditions
from app.services.retrieval.scope import SearchScope


def compiled(scope: SearchScope) -> str:
    stmt = (
        select(Chunk.id)
        .join(Document, Document.id == Chunk.document_id)
        .where(*access_conditions(scope))
    )
    return str(
        stmt.compile(
            dialect=postgresql.dialect(),  # type: ignore[no-untyped-call]
            compile_kwargs={"literal_binds": True},
        )
    )


def test_membership_workspace_and_deletion_are_always_enforced() -> None:
    user, workspace = uuid.uuid4(), uuid.uuid4()
    sql = compiled(SearchScope(workspace_id=workspace, user_id=user))
    assert f"chunks.workspace_id = '{workspace}'" in sql
    assert "documents.deleted_at IS NULL" in sql
    assert "FROM workspace_members" in sql
    assert f"workspace_members.user_id = '{user}'" in sql
    assert "workspaces.deleted_at IS NULL" in sql


def test_filters_narrow_but_never_replace_access() -> None:
    doc = uuid.uuid4()
    scope = SearchScope(
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        document_ids=(doc,),
        file_types=(FileType.PDF,),
        uploaded_from=datetime(2026, 1, 1, tzinfo=UTC),
    )
    sql = compiled(scope)
    assert f"chunks.document_id IN ('{doc}')" in sql
    assert "documents.file_type IN ('pdf')" in sql
    assert "documents.created_at >=" in sql
    assert "FROM workspace_members" in sql


def test_document_queries_are_scoped_without_a_chunk_cross_join() -> None:
    """Chunk-based clauses on a documents-only query would cross join chunks and leave
    documents from other workspaces unfiltered; documents use their own clauses."""
    user, workspace, doc = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    scope = SearchScope(workspace_id=workspace, user_id=user, document_ids=(doc,))
    sql = str(
        select(Document.id)
        .where(*document_access_conditions(scope))
        .compile(
            dialect=postgresql.dialect(),  # type: ignore[no-untyped-call]
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "chunks" not in sql
    assert f"documents.workspace_id = '{workspace}'" in sql
    assert f"documents.id IN ('{doc}')" in sql
    assert f"workspace_members.user_id = '{user}'" in sql
    assert "documents.deleted_at IS NULL" in sql
