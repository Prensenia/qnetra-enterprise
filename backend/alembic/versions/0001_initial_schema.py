"""initial Postgres schema (replaces the SQLite CREATE TABLE bootstrap)

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-04

"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

TABLES = [
    "generated_reports",
    "audit_logs_orm",
    "evidence_files",
    "notes",
    "api_keys",
    "audit_logs",
    "cases",
    "users",
]


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("email", sa.String(), primary_key=True),
        sa.Column("password", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("name", sa.String()),
        sa.Column("badge", sa.String()),
        sa.Column("agency", sa.String()),
    )

    op.create_table(
        "cases",
        sa.Column("case_id", sa.String(), primary_key=True),
        sa.Column("data", sa.Text(), nullable=False),
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("case_id", sa.String()),
        sa.Column("user_email", sa.String()),
        sa.Column("role", sa.String()),
        sa.Column("action", sa.String()),
        sa.Column("details", sa.Text()),
        sa.Column("timestamp_utc", sa.String()),
        sa.Column("payload_sha256", sa.String()),
        sa.Column("prev_hash", sa.String()),
    )
    op.create_index("ix_audit_logs_case_id", "audit_logs", ["case_id"])
    op.create_index("ix_audit_logs_timestamp_utc", "audit_logs", ["timestamp_utc"])

    op.create_table(
        "api_keys",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String()),
        sa.Column("key", sa.String()),
        sa.Column("created_at", sa.String()),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    op.create_table(
        "notes",
        sa.Column("case_id", sa.String(), primary_key=True),
        sa.Column("notes", sa.Text()),
    )

    op.create_table(
        "evidence_files",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("case_id", sa.String()),
        sa.Column("filename", sa.String()),
        sa.Column("file_type", sa.String()),
        sa.Column("client_sha256", sa.String()),
        sa.Column("server_sha256", sa.String()),
        sa.Column("uploaded_by", sa.String()),
        sa.Column("uploaded_at_ist", sa.String()),
    )
    op.create_index("ix_evidence_files_case_id", "evidence_files", ["case_id"])

    op.create_table(
        "audit_logs_orm",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("case_id", sa.String()),
        sa.Column("actor_id", sa.String()),
        sa.Column("actor_role", sa.String()),
        sa.Column("client_ip", sa.String()),
        sa.Column("action", sa.String()),
        sa.Column("target_hash_or_id", sa.String()),
        sa.Column("timestamp_ist", sa.String()),
    )
    op.create_index("ix_audit_logs_orm_case_id", "audit_logs_orm", ["case_id"])

    op.create_table(
        "generated_reports",
        sa.Column("report_id", sa.String(), primary_key=True),
        sa.Column("case_id", sa.String()),
        sa.Column("pdf_sha256", sa.String()),
        sa.Column("generated_by", sa.String()),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.text("false")),
        sa.Column("generated_at_ist", sa.String()),
    )
    op.create_index("ix_generated_reports_case_id", "generated_reports", ["case_id"])


def downgrade() -> None:
    for table in TABLES:
        op.drop_table(table)
