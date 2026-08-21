"""add verification tracking to reports

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-12

Note: as with 0002-0005, the autogenerate run against SQLite proposed
spurious NUMERIC->UUID alter_column calls on existing UUID columns (a
SQLite reflection artifact, not a real change). Removed — this migration
only adds the two new verification columns.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('reports', sa.Column('verified', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('reports', sa.Column('verification_method', sa.String(length=30), nullable=False, server_default='unverified'))


def downgrade() -> None:
    op.drop_column('reports', 'verification_method')
    op.drop_column('reports', 'verified')
