"""Alembic revision: add a truthful UTC upload timestamp to evidence rows.

P17-F03: uploaded_at_ist has always stored a UTC instant under an IST name. The
new uploaded_at_utc column is backfilled from that stored value (which is
already UTC), written going forward, and uploaded_at_ist stays for compatibility.
"""

from alembic import op
import sqlalchemy as sa

revision = "0015_evidence_uploaded_at_utc"
down_revision = "0014_byok_owner_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("evidence_files", sa.Column("uploaded_at_utc", sa.String(), nullable=True))
    # evidence_files is write-once by trigger; pause it for the backfill only.
    op.execute("ALTER TABLE evidence_files DISABLE TRIGGER trg_evidence_files_immutable")
    op.execute("UPDATE evidence_files SET uploaded_at_utc = uploaded_at_ist WHERE uploaded_at_utc IS NULL")
    op.execute("ALTER TABLE evidence_files ENABLE TRIGGER trg_evidence_files_immutable")


def downgrade() -> None:
    op.drop_column("evidence_files", "uploaded_at_utc")
