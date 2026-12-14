"""etl pipeline tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa
import pgvector.sqlalchemy
from sqlalchemy.dialects import postgresql

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('etl_runs',
    sa.Column('etl_run_id', sa.String(length=64), nullable=False),
    sa.Column('run_id', sa.String(length=64), nullable=True),
    sa.Column('run_type', sa.String(length=20), nullable=False),
    sa.Column('session_date', sa.Date(), nullable=True),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('counts', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('etl_run_id')
    )
    op.create_index(op.f('ix_etl_runs_run_id'), 'etl_runs', ['run_id'], unique=False)
    op.create_index(op.f('ix_etl_runs_session_date'), 'etl_runs', ['session_date'], unique=False)
    op.create_table('dq_results',
    sa.Column('etl_run_id', sa.String(length=64), nullable=False),
    sa.Column('check_id', sa.String(length=10), nullable=False),
    sa.Column('ticker', sa.String(length=32), nullable=False),
    sa.Column('level', sa.String(length=10), nullable=False),
    sa.Column('passed', sa.Boolean(), nullable=False),
    sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.ForeignKeyConstraint(['etl_run_id'], ['etl_runs.etl_run_id'], ),
    sa.PrimaryKeyConstraint('etl_run_id', 'check_id', 'ticker')
    )
    op.create_table('features_daily',
    sa.Column('ticker', sa.String(length=32), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('log_ret', sa.Float(), nullable=True),
    sa.Column('sq_ret', sa.Float(), nullable=True),
    sa.Column('parkinson_var', sa.Float(), nullable=True),
    sa.Column('rv_5', sa.Float(), nullable=True),
    sa.Column('rv_22', sa.Float(), nullable=True),
    sa.Column('india_vix', sa.Float(), nullable=True),
    sa.Column('is_ex_date', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['ticker'], ['watchlist.symbol'], ),
    sa.PrimaryKeyConstraint('ticker', 'day')
    )
    op.create_table('quarantine',
    sa.Column('id', sa.BigInteger(), autoincrement=True, nullable=False),
    sa.Column('etl_run_id', sa.String(length=64), nullable=False),
    sa.Column('source', sa.String(length=20), nullable=False),
    sa.Column('natural_key', sa.Text(), nullable=False),
    sa.Column('check_id', sa.String(length=10), nullable=False),
    sa.Column('reason', sa.Text(), nullable=False),
    sa.Column('row', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['etl_run_id'], ['etl_runs.etl_run_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source', 'natural_key', 'etl_run_id', name='uq_quarantine')
    )
    op.create_index(op.f('ix_quarantine_etl_run_id'), 'quarantine', ['etl_run_id'], unique=False)
    op.create_table('raw_payloads',
    sa.Column('source', sa.String(length=40), nullable=False),
    sa.Column('fetched_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('etl_run_id', sa.String(length=64), nullable=False),
    sa.Column('url', sa.Text(), nullable=True),
    sa.Column('payload', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['etl_run_id'], ['etl_runs.etl_run_id'], ),
    sa.PrimaryKeyConstraint('source', 'fetched_at')
    )
    op.create_index(op.f('ix_raw_payloads_etl_run_id'), 'raw_payloads', ['etl_run_id'], unique=False)
    op.add_column('filings', sa.Column('source', sa.String(length=20), server_default='nse_rss', nullable=False))
    op.drop_constraint(op.f('filings_first_seen_run_fkey'), 'filings', type_='foreignkey')
    op.drop_constraint(op.f('news_items_first_seen_run_fkey'), 'news_items', type_='foreignkey')
    # Rows ingested before the ETL pipeline existed point at agent runs; re-home them to one
    # placeholder ETL run so the new foreign key holds without deleting anything.
    op.execute("""
        INSERT INTO etl_runs (etl_run_id, run_type, mode, started_at, status, counts)
        SELECT 'legacy-pre-etl', 'legacy', 'demo', now(), 'ok', '{}'::jsonb
        WHERE EXISTS (SELECT 1 FROM news_items) OR EXISTS (SELECT 1 FROM filings)
    """)
    op.execute("UPDATE news_items SET first_seen_run = 'legacy-pre-etl'")
    op.execute("UPDATE filings SET first_seen_run = 'legacy-pre-etl'")
    op.create_foreign_key('filings_first_seen_run_fkey', 'filings', 'etl_runs', ['first_seen_run'], ['etl_run_id'])
    op.create_foreign_key('news_items_first_seen_run_fkey', 'news_items', 'etl_runs', ['first_seen_run'], ['etl_run_id'])
    op.add_column('watchlist', sa.Column('kind', sa.String(length=10), server_default='equity', nullable=False))


def downgrade() -> None:
    op.drop_column('watchlist', 'kind')
    op.drop_constraint('news_items_first_seen_run_fkey', 'news_items', type_='foreignkey')
    op.execute("DELETE FROM news_items WHERE first_seen_run NOT IN (SELECT run_id FROM runs)")
    op.create_foreign_key(op.f('news_items_first_seen_run_fkey'), 'news_items', 'runs', ['first_seen_run'], ['run_id'])
    op.drop_constraint('filings_first_seen_run_fkey', 'filings', type_='foreignkey')
    op.execute("DELETE FROM filings WHERE first_seen_run NOT IN (SELECT run_id FROM runs)")
    op.create_foreign_key(op.f('filings_first_seen_run_fkey'), 'filings', 'runs', ['first_seen_run'], ['run_id'])
    op.drop_column('filings', 'source')
    op.drop_index(op.f('ix_raw_payloads_etl_run_id'), table_name='raw_payloads')
    op.drop_table('raw_payloads')
    op.drop_index(op.f('ix_quarantine_etl_run_id'), table_name='quarantine')
    op.drop_table('quarantine')
    op.drop_table('features_daily')
    op.drop_table('dq_results')
    op.drop_index(op.f('ix_etl_runs_session_date'), table_name='etl_runs')
    op.drop_index(op.f('ix_etl_runs_run_id'), table_name='etl_runs')
    op.drop_table('etl_runs')
