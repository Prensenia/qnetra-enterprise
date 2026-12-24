"""Alembic revision: mark demo and test rows in users and cases.

Live rows created by mock or demo testing stay in the database (no deletes),
but they must be clearly marked so a report or a queue can tell them apart from
real complaints. Two boolean columns are added and only the known demo/test
rows are backfilled: mock.* accounts, the demo sign-in accounts, and the cases
filed by those accounts. Real rows and the audit chain are not touched.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import text

revision = "0018_demo_test_rows"
down_revision = "0017_runtime_settings"
branch_labels = None
depends_on = None

DEMO_USERS_SQL = """
UPDATE users
SET is_demo = true
WHERE is_demo = false
  AND (
    email LIKE 'mock.%@%'
    OR email IN ('victim.demo@citizen.in', 'demo.officer@demo.qnetra.in', 'demo.auditor@demo.qnetra.in')
  )
"""

# Explicit case ids from the live mock/demo checks plus any case filed by a
# mock.* address. The seeded cases 089, 094, 101 and CP-CYBER-2026-001 stay
# unmarked: they are the seeded dataset, not test traffic.
DEMO_CASES_SQL = """
UPDATE cases
SET is_demo = true
WHERE is_demo = false
  AND (
    case_id IN (
      'CYB-2026-102', 'CYB-2026-103', 'CYB-2026-104', 'CYB-2026-105', 'CYB-2026-106',
      'CYB-2026-107', 'CYB-2026-108', 'CYB-2026-109', 'CYB-2026-110', 'CYB-2026-111',
      'CYB-2026-112', 'CYB-2026-113', 'CYB-2026-114', 'CYB-2026-115', 'CYB-2026-116'
    )
    OR lower(coalesce(CAST(data AS jsonb)->'complainant'->>'email', '')) LIKE 'mock.%@%'
    OR lower(coalesce(CAST(data AS jsonb)->>'created_by_email', '')) LIKE 'mock.%@%'
  )
"""


def mark_demo_test_rows(conn) -> tuple[int, int]:
    """Backfill the demo/test marks on one connection; return (users, cases) counts.

    Kept as a named function so a test runs this exact SQL on a throwaway
    database and checks that real rows stay unmarked.
    """
    users = conn.execute(text(DEMO_USERS_SQL)).rowcount or 0
    cases = conn.execute(text(DEMO_CASES_SQL)).rowcount or 0
    return int(users), int(cases)


def upgrade() -> None:
    op.add_column("users", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("cases", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    mark_demo_test_rows(op.get_bind())


def downgrade() -> None:
    op.drop_column("cases", "is_demo")
    op.drop_column("users", "is_demo")
