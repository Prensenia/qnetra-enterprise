"""Alembic revision: acquisition fields on the evidence register.

Adds the exhibit number, source custodian, acquisition tool and version,
capture time and pre-acquisition hash to ``evidence_files``. All nullable so
existing rows stay valid.
"""

from alembic import op
import sqlalchemy as sa

revision = "0010_evidence_acquisition_fields"
down_revision = "0009_chain_provider_keys"
branch_labels = None
depends_on = None

COLUMNS = (
    "exhibit_number",
    "source_custodian",
    "acquisition_tool",
    "acquisition_tool_version",
    "captured_at",
    "hash_before",
)


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column("evidence_files", sa.Column(name, sa.String(), nullable=True))


def downgrade() -> None:
    for name in reversed(COLUMNS):
        op.drop_column("evidence_files", name)
