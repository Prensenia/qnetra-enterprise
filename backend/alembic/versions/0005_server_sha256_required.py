"""Alembic revision: an evidence row must carry the server digest of its bytes.

The server digest is the only value a later export can re-check, so a row without
it is unverifiable. Existing nulls are refused rather than filled with a guess:
the client digest is not proof of what was stored. Downgrade allows nulls again.
"""

from alembic import op
import sqlalchemy as sa

revision = "0005_server_sha256_required"
down_revision = "0004_chain_anchors_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Stop instead of inventing a digest: a copied value would certify itself.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM evidence_files WHERE server_sha256 IS NULL) THEN
                RAISE EXCEPTION
                    'evidence_files.server_sha256 has NULL rows; re-hash the stored blobs before upgrading';
            END IF;
        END $$;
        """
    )
    op.alter_column("evidence_files", "server_sha256", existing_type=sa.String(), nullable=False)


def downgrade() -> None:
    op.alter_column("evidence_files", "server_sha256", existing_type=sa.String(), nullable=True)
