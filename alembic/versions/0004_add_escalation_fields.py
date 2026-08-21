"""add escalation tracking fields to reports

Revision ID: 0004
Revises: 0003
Create Date: 2026-08-09

Note: as with 0002 and 0003, the autogenerate run against the SQLite dev
database proposed spurious NUMERIC->UUID alter_column calls on existing
UUID columns (a SQLite reflection artifact, not a real change). Those
were removed — this migration only adds the two new escalation-tracking
columns.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('reports', sa.Column('under_review_at', sa.DateTime(), nullable=True))
    op.add_column('reports', sa.Column('escalated_at', sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('reports', 'escalated_at')
    op.drop_column('reports', 'under_review_at')
