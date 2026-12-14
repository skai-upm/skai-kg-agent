"""explicit acceptance of a write-capable GraphDB account; write attempts

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

import app.models

revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("platform_settings") as batch:
        batch.add_column(sa.Column("kg_write_accepted_for", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("kg_write_accepted_by", sa.String(length=320), nullable=True))
        batch.add_column(sa.Column("kg_write_accepted_at", app.models.TZDateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("kg_writable_repos", sa.JSON(), nullable=True))
    op.create_table(
        "write_attempts",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("user_email", sa.String(length=320), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("run_id", sa.String(length=36), nullable=True),
        sa.Column("tool", sa.String(length=100), nullable=False),
        sa.Column("repository", sa.String(length=200), nullable=True),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("created_at", app.models.TZDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_write_attempts_created_at", "write_attempts", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_write_attempts_created_at", table_name="write_attempts")
    op.drop_table("write_attempts")
    # Without the acceptance, a write-capable endpoint must not stay usable.
    op.execute(sa.text("UPDATE platform_settings SET kg_status = 'unsafe' WHERE kg_write_accepted_for IS NOT NULL"))
    with op.batch_alter_table("platform_settings") as batch:
        batch.drop_column("kg_writable_repos")
        batch.drop_column("kg_write_accepted_at")
        batch.drop_column("kg_write_accepted_by")
        batch.drop_column("kg_write_accepted_for")
