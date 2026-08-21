"""add claim fields to reports

Revision ID: 0003
Revises: 0002
Create Date: 2026-08-09

Note: as with 0002, the autogenerate run against the SQLite dev database
proposed spurious NUMERIC->UUID alter_column calls on existing UUID
columns (a SQLite reflection artifact, not a real change). Those were
removed — this migration only adds the three new claim-related columns
and their index.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('reports', sa.Column('claim_reference_number', sa.String(length=40), nullable=True))
    op.add_column('reports', sa.Column('claim_document', sa.Text(), nullable=True))
    op.add_column('reports', sa.Column('filed_at', sa.DateTime(), nullable=True))
    op.create_index(op.f('ix_reports_claim_reference_number'), 'reports', ['claim_reference_number'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_reports_claim_reference_number'), table_name='reports')
    op.drop_column('reports', 'filed_at')
    op.drop_column('reports', 'claim_document')
    op.drop_column('reports', 'claim_reference_number')
