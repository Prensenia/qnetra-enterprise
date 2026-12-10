"""Alembic revision: audit client IP, evidence blobs, hashed API keys, case
sequence.

Additive only: no table or column that already holds data is dropped.
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_audit_and_evidence"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("audit_logs", sa.Column("client_ip", sa.String()))
    op.add_column("evidence_files", sa.Column("storage_path", sa.String()))
    op.add_column("evidence_files", sa.Column("size_bytes", sa.Integer()))
    # API keys are stored as a digest. The old plaintext column is left in place
    # because a migration that already ran must not be rewritten.
    op.add_column("api_keys", sa.Column("key_sha256", sa.String()))
    op.create_index("ix_api_keys_key_sha256", "api_keys", ["key_sha256"], unique=True)
    # Case numbers come from a sequence, so concurrent filings cannot collide.
    op.execute("CREATE SEQUENCE IF NOT EXISTS qnetra_case_seq START WITH 102")


def downgrade() -> None:
    op.execute("DROP SEQUENCE IF EXISTS qnetra_case_seq")
    op.drop_index("ix_api_keys_key_sha256", table_name="api_keys")
    op.drop_column("api_keys", "key_sha256")
    op.drop_column("evidence_files", "size_bytes")
    op.drop_column("evidence_files", "storage_path")
    op.drop_column("audit_logs", "client_ip")
