"""Alembic revision: record which digest scheme each audit row was written with.

Rows written before AUDIT_HMAC_KEY existed carry a plain SHA-256 digest. A verifier
that assumed the keyed value failed every one of them, and a verifier that fell
back by guessing would let a rewritten row pass as "old". This column fixes the
scheme per row, once, from the stored value itself; the check reads the column and
never the guess. No digest or payload is changed and no row is deleted.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "0008_audit_digest_scheme"
down_revision = "0007_verified_email_and_key_unit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "audit_logs",
        sa.Column("digest_scheme", sa.String(), nullable=False, server_default="hmac"),
    )
    # Imported here, not at module level: the migration runs in the release step
    # where the application package is on the path, and a collector must not need it.
    import sys

    sys.path.insert(0, ".")
    from app.audit import audit_digest  # noqa: E402

    bind = op.get_bind()
    rows = bind.execute(
        text(
            "SELECT id, case_id, user_email, role, client_ip, action, details, "
            "timestamp_utc, prev_hash, payload_sha256 FROM audit_logs"
        )
    ).mappings()
    legacy: list[str] = []
    for row in rows:
        entry = {
            "id": row["id"],
            "case_id": row["case_id"],
            "user_email": row["user_email"] or "",
            "role": row["role"] or "",
            "client_ip": row["client_ip"] or "",
            "action": row["action"] or "",
            "details": row["details"] or "",
            "timestamp_utc": row["timestamp_utc"] or "",
            "prev_hash": row["prev_hash"] or "",
        }
        if row["payload_sha256"] and audit_digest(entry) == row["payload_sha256"]:
            legacy.append(row["id"])
    if legacy:
        bind.execute(
            text("UPDATE audit_logs SET digest_scheme = 'sha256' WHERE id = ANY(:ids)"),
            {"ids": legacy},
        )


def downgrade() -> None:
    op.drop_column("audit_logs", "digest_scheme")
