"""Evaluation lab: dataset generation status, run progress, per-result diagnostics.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "eval_datasets",
        sa.Column(
            "status",
            sa.Enum(
                "generating", "ready", "failed",
                name="eval_dataset_status", native_enum=False, create_constraint=True, length=32,
            ),
            server_default="ready",
            nullable=False,
        ),
    )
    op.add_column("eval_datasets", sa.Column("error_message", sa.Text(), nullable=True))
    op.add_column(
        "eval_runs",
        sa.Column("total_questions", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "eval_runs",
        sa.Column("completed_questions", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "eval_results",
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
    )
    # Admin dashboard: failed ingestions and per-day feedback.
    op.create_index("ix_documents_status_updated_at", "documents", ["status", "updated_at"])
    op.create_index("ix_feedback_created_at", "feedback", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_feedback_created_at", table_name="feedback")
    op.drop_index("ix_documents_status_updated_at", table_name="documents")
    op.drop_column("eval_results", "metadata")
    op.drop_column("eval_runs", "completed_questions")
    op.drop_column("eval_runs", "total_questions")
    op.drop_column("eval_datasets", "error_message")
    op.drop_column("eval_datasets", "status")
