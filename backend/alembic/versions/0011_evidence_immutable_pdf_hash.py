"""Alembic revision: evidence rows are immutable and reports carry a digest.

A court exhibit row must never change or disappear after capture, so a trigger
rejects UPDATE and DELETE on ``evidence_files``. ``generated_reports.pdf_sha256``
is made NOT NULL; the migration refuses to alter the column if a legacy row has
no digest instead of inventing one.
"""

from alembic import op
import sqlalchemy as sa

revision = "0011_evidence_immutable_pdf_hash"
down_revision = "0010_evidence_acquisition_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION qnetra_block_evidence_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'evidence_files is write-once: % is not allowed', TG_OP;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_evidence_files_immutable
        BEFORE UPDATE OR DELETE ON evidence_files
        FOR EACH ROW EXECUTE FUNCTION qnetra_block_evidence_mutation()
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM generated_reports WHERE pdf_sha256 IS NULL) THEN
                RAISE EXCEPTION 'generated_reports has rows with no pdf_sha256; resolve them before this migration';
            END IF;
        END
        $$
        """
    )
    op.alter_column("generated_reports", "pdf_sha256", existing_type=sa.String(), nullable=False)


def downgrade() -> None:
    op.alter_column("generated_reports", "pdf_sha256", existing_type=sa.String(), nullable=True)
    op.execute("DROP TRIGGER IF EXISTS trg_evidence_files_immutable ON evidence_files")
    op.execute("DROP FUNCTION IF EXISTS qnetra_block_evidence_mutation()")
