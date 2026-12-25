"""Schema guard rails that are cheap to check without a database."""

from __future__ import annotations

from sqlalchemy import Index, Table, UniqueConstraint

from app.db import models  # noqa: F401 - registers tables
from app.db.base import Base

EXPECTED_TABLES = {
    "users",
    "refresh_tokens",
    "password_reset_tokens",
    "workspaces",
    "workspace_members",
    "documents",
    "document_pages",
    "chunks",
    "chat_threads",
    "messages",
    "feedback",
    "document_insights",
    "workspace_invitations",
    "pinned_notes",
    "query_logs",
    "practice_tests",
    "practice_attempts",
    "flashcard_reviews",
}


def _leading_columns(table: Table) -> set[str]:
    """Columns that are the first column of some index, unique constraint or PK."""
    leading: set[str] = set()
    for index in table.indexes:
        if isinstance(index, Index) and index.columns:
            leading.add(next(iter(index.columns)).name)
    for constraint in table.constraints:
        if isinstance(constraint, UniqueConstraint) and constraint.columns:
            leading.add(next(iter(constraint.columns)).name)
    leading.update(column.name for column in list(table.primary_key.columns)[:1])
    return leading


def test_all_tables_registered() -> None:
    assert set(Base.metadata.tables) == EXPECTED_TABLES


def test_every_foreign_key_is_indexed() -> None:
    missing = [
        f"{table.name}.{fk.parent.name}"
        for table in Base.metadata.tables.values()
        for fk in table.foreign_keys
        if fk.parent.name not in _leading_columns(table)
    ]
    assert missing == [], f"foreign keys without a leading index: {missing}"


def test_chunk_search_indexes_present() -> None:
    chunks = Base.metadata.tables["chunks"]
    by_name = {str(index.name): index for index in chunks.indexes}
    hnsw = by_name["ix_chunks_embedding_hnsw"]
    assert hnsw.dialect_options["postgresql"]["using"] == "hnsw"
    assert hnsw.dialect_options["postgresql"]["ops"] == {"embedding": "vector_cosine_ops"}
    assert by_name["ix_chunks_content_tsv"].dialect_options["postgresql"]["using"] == "gin"
