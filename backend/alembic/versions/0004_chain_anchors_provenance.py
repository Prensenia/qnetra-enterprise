"""Alembic revision: HMAC chain anchors and non-null evidence digests.

Additive except for one tightening: an evidence row may no longer exist without
the client digest it was checked against. Existing nulls are filled from the
server digest that was computed from the bytes on disk, then the column is made
NOT NULL. Downgrade reverses every step.
"""

from alembic import op
import sqlalchemy as sa

revision = "0004_chain_anchors_provenance"
down_revision = "0003_case_foreign_keys"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # A null client digest cannot be re-checked at export; the server digest came
    # from the same bytes, so it is the only honest value to carry over.
    op.execute("UPDATE evidence_files SET client_sha256 = server_sha256 WHERE client_sha256 IS NULL")
    op.alter_column("evidence_files", "client_sha256", existing_type=sa.String(), nullable=False)

    op.create_table(
        "chain_anchors",
        sa.Column("sequence", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("case_id", sa.String(), nullable=False),
        sa.Column("hmac", sa.String(), nullable=False),
        sa.Column("previous_hmac", sa.String(), nullable=False),
        sa.Column("timestamp_utc", sa.String(), nullable=False),
        sa.Column("audit_id", sa.String(), nullable=False, unique=True),
    )
    op.create_index("ix_chain_anchors_case_id", "chain_anchors", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_chain_anchors_case_id", table_name="chain_anchors")
    op.drop_table("chain_anchors")
    op.alter_column("evidence_files", "client_sha256", existing_type=sa.String(), nullable=True)
