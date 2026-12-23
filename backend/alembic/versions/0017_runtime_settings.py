"""Alembic revision: runtime settings table for live operator switches.

Holds the demo-mode switch so an operator can turn demo sign-in on or off from
the database without a Render env change or redeploy.
"""

from alembic import op
import sqlalchemy as sa

revision = "0017_runtime_settings"
down_revision = "0016_evidence_blobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "runtime_settings",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("value", sa.String(), nullable=False),
        sa.Column("updated_by", sa.String()),
        sa.Column("updated_at", sa.String()),
    )


def downgrade() -> None:
    op.drop_table("runtime_settings")
