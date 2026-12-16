"""Alembic revision: every audit row carries its chain digest.

``audit_logs.payload_sha256`` is made NOT NULL. The migration refuses to alter
the column if a legacy row has no digest instead of inventing one.
"""

from alembic import op
import sqlalchemy as sa

revision = "0012_audit_payload_required"
down_revision = "0011_evidence_immutable_pdf_hash"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM audit_logs WHERE payload_sha256 IS NULL) THEN
                RAISE EXCEPTION 'audit_logs has rows with no payload_sha256; resolve them before this migration';
            END IF;
        END
        $$
        """
    )
    op.alter_column("audit_logs", "payload_sha256", existing_type=sa.String(), nullable=False)


def downgrade() -> None:
    op.alter_column("audit_logs", "payload_sha256", existing_type=sa.String(), nullable=True)
