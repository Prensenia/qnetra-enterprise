"""Alembic revision: existing BYOK provider keys belong to their creator.

P18-F01: provider_credentials rows are now read and toggled per owner. An
existing row goes to the account named in created_by, or to the seeded admin
when both owner_email and created_by are empty. No key material is changed.
"""

import os

import sqlalchemy as sa
from alembic import op

revision = "0014_byok_owner_scope"
down_revision = "0013_audit_digest_scheme_guard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    admin_email = (os.getenv("SEED_ADMIN_EMAIL", "").strip() or "admin@cybernautics.in").lower()
    op.execute(
        sa.text(
            "UPDATE provider_credentials "
            "SET owner_email = COALESCE(NULLIF(created_by, ''), :admin) "
            "WHERE owner_email IS NULL OR owner_email = ''"
        ).bindparams(admin=admin_email)
    )


def downgrade() -> None:
    # The backfill is data repair; the previous schema has no separate value to restore.
    pass
