"""Add brand_policies table for per-brand recovery configuration.

Revision ID: 0002_brand_policies
Revises: 0001_initial_schema
Create Date: 2026-12-27 15:10:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0002_brand_policies"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "brand_policies",
        sa.Column("brand", sa.String(length=128), nullable=False),
        sa.Column("default_language", sa.String(length=16), nullable=False),
        sa.Column("allowed_slots_json", sa.JSON(), nullable=False),
        sa.Column("reminder_enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("brand"),
    )


def downgrade() -> None:
    op.drop_table("brand_policies")
