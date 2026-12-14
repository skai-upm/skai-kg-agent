"""agent-generated files with temporary public download links

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

import app.models

revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "generated_files",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("conversation_id", sa.String(length=36), nullable=True),
        sa.Column("filename", sa.String(length=120), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("created_at", app.models.TZDateTime(timezone=True), nullable=False),
        sa.Column("expires_at", app.models.TZDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["conversation_id"], ["conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_index(op.f("ix_generated_files_user_id"), "generated_files", ["user_id"], unique=False)
    op.create_index(op.f("ix_generated_files_conversation_id"), "generated_files", ["conversation_id"], unique=False)
    op.create_index(op.f("ix_generated_files_expires_at"), "generated_files", ["expires_at"], unique=False)


def downgrade() -> None:
    # Rows go; the bytes under DATA_DIR/files are removed by hand (or left for the next upgrade's cleanup).
    op.drop_index(op.f("ix_generated_files_expires_at"), table_name="generated_files")
    op.drop_index(op.f("ix_generated_files_conversation_id"), table_name="generated_files")
    op.drop_index(op.f("ix_generated_files_user_id"), table_name="generated_files")
    op.drop_table("generated_files")
