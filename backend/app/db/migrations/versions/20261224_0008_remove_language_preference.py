"""remove the language preference: replies follow the question

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-24 10:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_column("users", "preferred_language")


def downgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "preferred_language", sa.String(length=8), server_default="auto", nullable=False
        ),
    )
