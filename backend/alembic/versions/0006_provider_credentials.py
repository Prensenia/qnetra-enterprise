"""Alembic revision: encrypted provider keys for BYOK.

One row per provider per account. The key is a Fernet ciphertext; the plaintext
is never stored, and only the mask and fingerprint are read back.
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_provider_credentials"
down_revision = "0005_server_sha256_required"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provider_credentials",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("owner_email", sa.String(), nullable=False),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("masked_hint", sa.String(), nullable=False),
        sa.Column("key_fingerprint", sa.String(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.UniqueConstraint("provider", "owner_email", name="uq_provider_owner"),
    )
    op.create_index("ix_provider_credentials_provider", "provider_credentials", ["provider"])
    op.create_index("ix_provider_credentials_owner_email", "provider_credentials", ["owner_email"])


def downgrade() -> None:
    op.drop_index("ix_provider_credentials_owner_email", table_name="provider_credentials")
    op.drop_index("ix_provider_credentials_provider", table_name="provider_credentials")
    op.drop_table("provider_credentials")
