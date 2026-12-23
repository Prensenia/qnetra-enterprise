"""Alembic revision: store evidence bytes in Postgres for diskless hosts.

A free hosting instance has no persistent disk, so a redeploy lost the blob and
the Section 63 export returned 409. The evidence_blobs table keeps one blob per
evidence row; EVIDENCE_STORAGE=db turns on the copy at upload. The digest in
evidence_files stays the source of truth: bytes read from the table are re-hashed
and compared with server_sha256 on every download and export.
"""

from alembic import op
import sqlalchemy as sa

revision = "0016_evidence_blobs"
down_revision = "0015_evidence_uploaded_at_utc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "evidence_blobs",
        sa.Column("evidence_id", sa.String(), sa.ForeignKey("evidence_files.id"), primary_key=True),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("evidence_blobs")
