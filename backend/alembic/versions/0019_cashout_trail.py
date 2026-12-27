"""Alembic revision: person records and fiat cash-out hops.

Adds two first-class case record tables so a money trail can run from the
victim's bank or UPI payment to the receiving account, to a P2P buyer or mule,
to an exchange deposit or wallet, with the links kept in the database.
"""

from alembic import op
import sqlalchemy as sa

revision = "0019_cashout_trail"
down_revision = "0018_demo_test_rows"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "case_persons",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("case_id", sa.String(), sa.ForeignKey("cases.case_id"), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("aliases", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("phones", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("upi_ids", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("bank_account", sa.String()),
        sa.Column("ifsc", sa.String()),
        sa.Column("pan", sa.String()),
        sa.Column("fir_reference", sa.String()),
        sa.Column("notes", sa.Text()),
        sa.Column("linked_node_ids", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("linked_edge_ids", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("created_by", sa.String()),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index("ix_case_persons_case_id", "case_persons", ["case_id"])
    op.create_table(
        "cashout_hops",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("case_id", sa.String(), sa.ForeignKey("cases.case_id"), nullable=False),
        sa.Column("from_party", sa.String(), nullable=False),
        sa.Column("to_party", sa.String(), nullable=False),
        sa.Column("from_node_id", sa.String()),
        sa.Column("to_node_id", sa.String()),
        sa.Column("from_person_id", sa.String(), sa.ForeignKey("case_persons.id")),
        sa.Column("to_person_id", sa.String(), sa.ForeignKey("case_persons.id")),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("currency", sa.String(), nullable=False, server_default="INR"),
        sa.Column("occurred_at", sa.String()),
        sa.Column("source_reference", sa.String(), nullable=False),
        sa.Column("evidence_id", sa.String(), sa.ForeignKey("evidence_files.id")),
        sa.Column("previous_hop_id", sa.String()),
        sa.Column("created_by", sa.String()),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index("ix_cashout_hops_case_id", "cashout_hops", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_cashout_hops_case_id", table_name="cashout_hops")
    op.drop_table("cashout_hops")
    op.drop_index("ix_case_persons_case_id", table_name="case_persons")
    op.drop_table("case_persons")
