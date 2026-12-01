"""Create trade_submissions to stop a run leg from being sent twice (Decision 018).

Revision ID: 20261201_0009
Revises: 20261112_0008
"""

import sqlalchemy as sa
from alembic import op

revision = "20261201_0009"
down_revision = "20261112_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trade_submissions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("account_hash", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("side", sa.Text(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["run_id"], ["optimization_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "account_hash", "symbol", name="trade_submissions_run_account_symbol"),
    )


def downgrade() -> None:
    op.drop_table("trade_submissions")
