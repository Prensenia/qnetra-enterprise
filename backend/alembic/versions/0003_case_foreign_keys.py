"""Alembic revision: evidence and reports belong to a case row.

The JSON case store and the evidence table had no link, so an evidence row could
name a case that never existed. The constraints are added ``NOT VALID``: they
apply to every new write, and existing rows are not rewritten or deleted by a
migration that already ran. Run ``VALIDATE CONSTRAINT`` after checking the data.

Revision ID: 0003_case_foreign_keys
Revises: 0002_audit_and_evidence
"""

from alembic import op

revision = "0003_case_foreign_keys"
down_revision = "0002_audit_and_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'fk_evidence_case'
            ) THEN
                ALTER TABLE evidence_files
                    ADD CONSTRAINT fk_evidence_case
                    FOREIGN KEY (case_id) REFERENCES cases (case_id) NOT VALID;
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'fk_report_case'
            ) THEN
                ALTER TABLE generated_reports
                    ADD CONSTRAINT fk_report_case
                    FOREIGN KEY (case_id) REFERENCES cases (case_id) NOT VALID;
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE evidence_files DROP CONSTRAINT IF EXISTS fk_evidence_case")
    op.execute("ALTER TABLE generated_reports DROP CONSTRAINT IF EXISTS fk_report_case")
