"""Alembic revision: add a truthful UTC upload timestamp to evidence rows.

P17-F03: uploaded_at_ist has always stored a UTC instant under an IST name. The
new uploaded_at_utc column is written for new rows, and uploaded_at_ist stays for
compatibility. Existing evidence rows are not updated: the table is write-once,
so readers fall back to uploaded_at_ist when uploaded_at_utc is empty.
"""

from alembic import op
import sqlalchemy as sa

revision = "0015_evidence_uploaded_at_utc"
down_revision = "0014_byok_owner_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add the column only; never update an existing evidence row in a migration.
    op.add_column("evidence_files", sa.Column("uploaded_at_utc", sa.String(), nullable=True))


def downgrade() -> None:
    # Reverse the add-only change; existing evidence rows were not touched.
    op.drop_column("evidence_files", "uploaded_at_utc")
