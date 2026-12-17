"""biginteger_fill_timestamps

Revision ID: 0ac4f5dc5aa5
Revises: c8e4a7aefb28
Create Date: 2026-12-17 15:31:11.769365
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = '0ac4f5dc5aa5'
down_revision: Union[str, None] = 'c8e4a7aefb28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    op.alter_column(
        "fill_sync_state",
        "last_fill_timestamp_us",
        existing_type=sa.INTEGER(),
        type_=sa.BigInteger(),
        existing_nullable=True,
    )
    op.alter_column(
        "fills",
        "executed_at_us",
        existing_type=sa.INTEGER(),
        type_=sa.BigInteger(),
        existing_nullable=False,
    )


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    op.alter_column(
        "fills",
        "executed_at_us",
        existing_type=sa.BigInteger(),
        type_=sa.INTEGER(),
        existing_nullable=False,
    )
    op.alter_column(
        "fill_sync_state",
        "last_fill_timestamp_us",
        existing_type=sa.BigInteger(),
        type_=sa.INTEGER(),
        existing_nullable=True,
    )

