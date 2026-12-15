"""Alembic revision: encrypted BYOK keys for blockchain data providers.

One row per chain provider. The raw key is encrypted with the same Fernet cipher
used for model provider keys; only the mask and fingerprint are read back.
"""

from alembic import op
import sqlalchemy as sa

revision = "0009_chain_provider_keys"
down_revision = "0008_audit_digest_scheme"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chain_provider_keys",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("encrypted_key", sa.Text(), nullable=False),
        sa.Column("masked_hint", sa.String(), nullable=False),
        sa.Column("key_fingerprint", sa.String(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.UniqueConstraint("provider", name="uq_chain_provider"),
    )
    op.create_index("ix_chain_provider_keys_provider", "chain_provider_keys", ["provider"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_chain_provider_keys_provider", table_name="chain_provider_keys")
    op.drop_table("chain_provider_keys")
