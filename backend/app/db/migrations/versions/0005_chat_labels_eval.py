"""chat log, label split/owner, evaluation reports (Phase 7)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'chat_log',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('asked_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('user_email', sa.String(length=200)),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('answer', sa.Text(), nullable=False),
        sa.Column('cited_ids', ARRAY(sa.Text()), nullable=False, server_default='{}'),
        sa.Column('method', sa.String(length=20), nullable=False),
        sa.Column('model', sa.String(length=80)),
        sa.Column('tokens_in', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('tokens_out', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('refused', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column('labels', sa.Column('split', sa.String(length=10), nullable=False,
                                      server_default='test'))
    op.add_column('labels', sa.Column('labelled_by', sa.String(length=200)))
    op.add_column('labels', sa.Column('note', sa.Text()))
    op.create_table(
        'eval_reports',
        sa.Column('id', sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column('mode', sa.String(length=10), nullable=False),
        sa.Column('report', JSONB(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('eval_reports')
    op.drop_column('labels', 'note')
    op.drop_column('labels', 'labelled_by')
    op.drop_column('labels', 'split')
    op.drop_table('chat_log')
