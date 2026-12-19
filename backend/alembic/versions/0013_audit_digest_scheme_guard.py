"""Alembic revision: pin each audit row's digest scheme in the database.

P13-F01: digest_scheme told the verifier whether a row was keyed (hmac) or
predates the key (sha256), so a database writer could demote a keyed row to
'sha256' and then recompute an unkeyed digest. A check constraint allows only
the two known schemes, and a trigger refuses any demotion of a keyed row.
"""

from alembic import op

revision = "0013_audit_digest_scheme_guard"
down_revision = "0012_audit_payload_required"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM audit_logs WHERE digest_scheme NOT IN ('hmac', 'sha256')) THEN
                RAISE EXCEPTION 'audit_logs has rows with an unknown digest_scheme; resolve them before this migration';
            END IF;
        END
        $$
        """
    )
    op.execute(
        """
        ALTER TABLE audit_logs
        ADD CONSTRAINT ck_audit_logs_digest_scheme
        CHECK (digest_scheme IN ('hmac', 'sha256'))
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION qnetra_block_digest_demotion() RETURNS trigger AS $$
        BEGIN
            IF OLD.digest_scheme = 'hmac' AND NEW.digest_scheme <> 'hmac' THEN
                RAISE EXCEPTION 'digest_scheme of a keyed audit row cannot be demoted from hmac to %', NEW.digest_scheme;
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_logs_digest_scheme_guard
        BEFORE UPDATE OF digest_scheme ON audit_logs
        FOR EACH ROW EXECUTE FUNCTION qnetra_block_digest_demotion()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_logs_digest_scheme_guard ON audit_logs")
    op.execute("DROP FUNCTION IF EXISTS qnetra_block_digest_demotion()")
    op.execute("ALTER TABLE audit_logs DROP CONSTRAINT IF EXISTS ck_audit_logs_digest_scheme")
