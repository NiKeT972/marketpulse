"""volatility forecast tables

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-06
"""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'vol_forecasts',
        sa.Column('ticker', sa.String(length=32), sa.ForeignKey('watchlist.symbol'), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('model', sa.String(length=20), nullable=False),
        sa.Column('horizon', sa.SmallInteger(), nullable=False),
        sa.Column('sigma2_hat', sa.Float(), nullable=False),
        sa.Column('fitted_through', sa.Date(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('ticker', 'day', 'model', 'horizon'),
        sa.CheckConstraint('fitted_through < day', name='ck_vol_forecasts_no_lookahead'),
    )
    op.create_table(
        'backtest_results',
        sa.Column('ticker', sa.String(length=32), sa.ForeignKey('watchlist.symbol'), nullable=False),
        sa.Column('model', sa.String(length=20), nullable=False),
        sa.Column('window_end', sa.Date(), nullable=False),
        sa.Column('n', sa.Integer(), nullable=False),
        sa.Column('qlike', sa.Float()),
        sa.Column('qlike_sq', sa.Float()),
        sa.Column('qlike_60', sa.Float()),
        sa.Column('rmse_vol', sa.Float()),
        sa.Column('var95_breach_rate', sa.Float()),
        sa.Column('kupiec_p', sa.Float()),
        sa.Column('dm_stat_vs_ewma', sa.Float()),
        sa.Column('dm_p', sa.Float()),
        sa.Column('is_champion', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('ticker', 'model', 'window_end'),
    )


def downgrade() -> None:
    op.drop_table('backtest_results')
    op.drop_table('vol_forecasts')
