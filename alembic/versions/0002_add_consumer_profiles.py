"""add consumer_profiles table

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-08

Note: the autogenerate run that produced this also proposed altering
reports.id / outage_events.id / reports.outage_event_id from NUMERIC to
UUID — that's a false positive from generating against a SQLite dev
database (SQLite has no native UUID type, so it reflects existing UUID
columns as NUMERIC). Those columns are already UUID against Postgres
(see 0001), so those alter_column calls were removed from this migration.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0002'
down_revision: Union[str, Sequence[str], None] = '0001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'consumer_profiles',
        sa.Column('phone_number', sa.String(length=20), nullable=False),
        sa.Column('area_type', sa.Enum('corporation', 'urban', 'municipality', 'rural', name='areatype'), nullable=False),
        sa.Column('area_code', sa.String(length=50), nullable=True),
        sa.Column('preferred_channel', sa.Enum('sms', 'app', name='channel'), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('phone_number'),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('consumer_profiles')
