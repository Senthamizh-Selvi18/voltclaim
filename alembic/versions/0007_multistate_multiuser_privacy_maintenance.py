"""add multi-state, multi-user, privacy, maintenance, idempotency support

Revision ID: 0007
Revises: 0006
Create Date: 2026-08-16

Covers, in one migration, the schema for:
  - multi-state compensation rules (reports.state)
  - household/multi-user duplicate-claim prevention (connection_id on
    both reports and consumer_profiles)
  - planned-maintenance exclusion (new planned_maintenance table)
  - Twilio webhook-retry idempotency (new processed_webhooks table,
    reports.created_by_sid / closed_by_sid)
  - privacy opt-out (consumer_profiles.opted_out)
  - the report-level exclusion reason (reports.excluded_reason)

Note: as with 0002-0006, the autogenerate run against SQLite proposed
spurious NUMERIC->UUID alter_column calls on existing UUID columns (a
SQLite reflection artifact, not a real change) — removed here.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0007'
down_revision: Union[str, Sequence[str], None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'planned_maintenance',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('area_type', sa.Enum('corporation', 'urban', 'municipality', 'rural', name='areatype'), nullable=False),
        sa.Column('area_code', sa.String(length=50), nullable=True),
        sa.Column('start_time', sa.DateTime(), nullable=False),
        sa.Column('end_time', sa.DateTime(), nullable=False),
        sa.Column('announced_at', sa.DateTime(), nullable=False),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_planned_maintenance_area_code'), 'planned_maintenance', ['area_code'], unique=False)

    op.create_table(
        'processed_webhooks',
        sa.Column('sid', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('sid'),
    )

    op.add_column('consumer_profiles', sa.Column('connection_id', sa.String(length=50), nullable=True))
    op.add_column('consumer_profiles', sa.Column('opted_out', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_index(op.f('ix_consumer_profiles_connection_id'), 'consumer_profiles', ['connection_id'], unique=False)

    op.add_column('reports', sa.Column('state', sa.String(length=30), nullable=False, server_default='tamil_nadu'))
    op.add_column('reports', sa.Column('connection_id', sa.String(length=50), nullable=True))
    op.add_column('reports', sa.Column('created_by_sid', sa.String(length=64), nullable=True))
    op.add_column('reports', sa.Column('closed_by_sid', sa.String(length=64), nullable=True))
    op.add_column('reports', sa.Column('excluded_reason', sa.Text(), nullable=True))
    op.create_index(op.f('ix_reports_closed_by_sid'), 'reports', ['closed_by_sid'], unique=False)
    op.create_index(op.f('ix_reports_connection_id'), 'reports', ['connection_id'], unique=False)
    op.create_index(op.f('ix_reports_created_by_sid'), 'reports', ['created_by_sid'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_reports_created_by_sid'), table_name='reports')
    op.drop_index(op.f('ix_reports_connection_id'), table_name='reports')
    op.drop_index(op.f('ix_reports_closed_by_sid'), table_name='reports')
    op.drop_column('reports', 'excluded_reason')
    op.drop_column('reports', 'closed_by_sid')
    op.drop_column('reports', 'created_by_sid')
    op.drop_column('reports', 'connection_id')
    op.drop_column('reports', 'state')

    op.drop_index(op.f('ix_consumer_profiles_connection_id'), table_name='consumer_profiles')
    op.drop_column('consumer_profiles', 'opted_out')
    op.drop_column('consumer_profiles', 'connection_id')

    op.drop_table('processed_webhooks')
    op.drop_index(op.f('ix_planned_maintenance_area_code'), table_name='planned_maintenance')
    op.drop_table('planned_maintenance')
