"""add language field to consumer_profiles

Revision ID: 0005
Revises: 0004
Create Date: 2026-08-12

Note: as with 0002-0004, the autogenerate run against SQLite proposed
spurious NUMERIC->UUID alter_column calls on existing UUID columns (a
SQLite reflection artifact, not a real change). Removed — this migration
only adds the one new column.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('consumer_profiles', sa.Column('language', sa.String(length=5), nullable=False, server_default='en'))


def downgrade() -> None:
    op.drop_column('consumer_profiles', 'language')
