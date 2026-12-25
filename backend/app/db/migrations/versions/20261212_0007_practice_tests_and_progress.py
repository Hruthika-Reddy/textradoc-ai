"""practice tests and progress

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-12 06:10:29.366283
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "practice_tests",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column(
            "document_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False),
        sa.Column("time_limit_minutes", sa.Integer(), nullable=True),
        sa.Column(
            "questions",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="[]",
            nullable=False,
        ),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_practice_tests_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_practice_tests_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_practice_tests")),
    )
    op.create_index(op.f("ix_practice_tests_user_id"), "practice_tests", ["user_id"], unique=False)
    op.create_index(
        "ix_practice_tests_workspace_id_user_id_created_at",
        "practice_tests",
        ["workspace_id", "user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "flashcard_reviews",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("card_key", sa.String(length=64), nullable=False),
        sa.Column("front", sa.Text(), nullable=False),
        sa.Column("known", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["document_id"],
            ["documents.id"],
            name=op.f("fk_flashcard_reviews_document_id_documents"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_flashcard_reviews_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_flashcard_reviews_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_flashcard_reviews")),
        sa.UniqueConstraint(
            "user_id",
            "document_id",
            "card_key",
            name=op.f("uq_flashcard_reviews_user_id_document_id_card_key"),
        ),
    )
    op.create_index(
        op.f("ix_flashcard_reviews_document_id"), "flashcard_reviews", ["document_id"], unique=False
    )
    op.create_index(
        "ix_flashcard_reviews_workspace_id_user_id",
        "flashcard_reviews",
        ["workspace_id", "user_id"],
        unique=False,
    )
    op.create_table(
        "practice_attempts",
        sa.Column("test_id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "answers", postgresql.JSONB(astext_type=sa.Text()), server_default="[]", nullable=False
        ),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["test_id"],
            ["practice_tests.id"],
            name=op.f("fk_practice_attempts_test_id_practice_tests"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_practice_attempts_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_practice_attempts_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_practice_attempts")),
    )
    op.create_index(
        op.f("ix_practice_attempts_test_id"), "practice_attempts", ["test_id"], unique=False
    )
    op.create_index(
        op.f("ix_practice_attempts_user_id"), "practice_attempts", ["user_id"], unique=False
    )
    op.create_index(
        "ix_practice_attempts_workspace_id_user_id_created_at",
        "practice_attempts",
        ["workspace_id", "user_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_practice_attempts_workspace_id_user_id_created_at", table_name="practice_attempts"
    )
    op.drop_index(op.f("ix_practice_attempts_user_id"), table_name="practice_attempts")
    op.drop_index(op.f("ix_practice_attempts_test_id"), table_name="practice_attempts")
    op.drop_table("practice_attempts")
    op.drop_index("ix_flashcard_reviews_workspace_id_user_id", table_name="flashcard_reviews")
    op.drop_index(op.f("ix_flashcard_reviews_document_id"), table_name="flashcard_reviews")
    op.drop_table("flashcard_reviews")
    op.drop_index("ix_practice_tests_workspace_id_user_id_created_at", table_name="practice_tests")
    op.drop_index(op.f("ix_practice_tests_user_id"), table_name="practice_tests")
    op.drop_table("practice_tests")
