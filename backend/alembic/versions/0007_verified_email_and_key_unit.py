"""Alembic revision: proved email ownership and a unit on every API key.

A complaint is readable by the account that owns its complainant address, so that
address has to be proved before it opens anything. Existing staff rows are
verified because an operator created them; self-registered citizen rows stay
unverified until a verification path exists.

A machine API key used to skip the case-scope check entirely. It now carries the
unit that issued it, so the same rule applies to a key as to an officer.
"""

from alembic import op
import sqlalchemy as sa

revision = "0007_verified_email_and_key_unit"
down_revision = "0006_provider_credentials"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    # Staff accounts are created by an operator, not by a public form.
    op.execute("UPDATE users SET email_verified = true WHERE lower(role) <> 'citizen'")
    op.add_column("api_keys", sa.Column("agency", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("api_keys", "agency")
    op.drop_column("users", "email_verified")
