"""remember which repository list each conversation last answered with

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # NULL on existing conversations: their next message gets the current repository list.
    with op.batch_alter_table("conversations") as batch:
        batch.add_column(sa.Column("repos_fingerprint", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("conversations") as batch:
        batch.drop_column("repos_fingerprint")
