"""Allow CSV documents.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OLD = ("pdf", "docx", "pptx", "txt", "md", "url")
_NEW = (*_OLD, "csv")


def _allow(values: tuple[str, ...]) -> None:
    allowed = ", ".join(f"'{value}'" for value in values)
    op.drop_constraint(op.f("ck_documents_file_type"), "documents", type_="check")
    op.create_check_constraint(
        op.f("ck_documents_file_type"), "documents", f"file_type IN ({allowed})"
    )


def upgrade() -> None:
    _allow(_NEW)


def downgrade() -> None:
    op.execute("DELETE FROM documents WHERE file_type = 'csv'")
    _allow(_OLD)
