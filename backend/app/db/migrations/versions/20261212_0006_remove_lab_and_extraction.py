"""Remove the evaluation lab and structured extraction (the app is now for students).

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-12
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("eval_results", "eval_runs", "eval_questions", "eval_datasets"):
        op.drop_table(table)
    op.drop_table("extraction_jobs")


def downgrade() -> None:
    # The tables were created across several earlier revisions together with changes to
    # other tables, and their data is gone, so this step cannot be reversed.
    raise RuntimeError("Revision 0006 removed the evaluation lab and extraction for good.")
