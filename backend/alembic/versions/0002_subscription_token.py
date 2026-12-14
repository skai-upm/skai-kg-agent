"""switch the license to the owner's Claude subscription token

Adds the credential generation counter and the usage cost kind, and clears any stored Console
API key so the admin connects a subscription token. Usage history and conversations are kept;
existing usage rows are marked as Console-billed costs.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("platform_settings") as batch:
        batch.add_column(sa.Column("license_generation", sa.Integer(), nullable=False, server_default="0"))
    with op.batch_alter_table("usage_records") as batch:
        # server_default marks every existing row as a historical Console cost.
        batch.add_column(sa.Column("cost_kind", sa.String(length=32), nullable=False, server_default="console"))
    clear_console_key()


def clear_console_key() -> None:
    """Remove Console key material. Idempotent: a later run finds nothing that is not a token."""
    op.execute(
        sa.text(
            "UPDATE platform_settings SET license_ciphertext = NULL, license_last4 = NULL, "
            "license_status = 'not_connected', license_status_reason = NULL, "
            "license_connected_by = NULL, license_connected_at = NULL, "
            "license_generation = license_generation + 1 "
            "WHERE license_ciphertext IS NOT NULL OR license_status <> 'not_connected'"
        )
    )


def downgrade() -> None:
    # The subscription token cannot be used as a Console key: clear it before dropping the columns.
    op.execute(
        sa.text(
            "UPDATE platform_settings SET license_ciphertext = NULL, license_last4 = NULL, "
            "license_status = 'not_connected', license_status_reason = NULL, "
            "license_connected_by = NULL, license_connected_at = NULL"
        )
    )
    with op.batch_alter_table("usage_records") as batch:
        batch.drop_column("cost_kind")
    with op.batch_alter_table("platform_settings") as batch:
        batch.drop_column("license_generation")
