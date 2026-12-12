"""Test values for the seed path.

The seed writes no password of its own any more, so the suite supplies the
values it logs in with. This file runs before any test imports ``app``, which is
when the seed reads these variables.
"""

import os

os.environ.setdefault("SEED_ADMIN_PASSWORD", "Admin@123")
os.environ.setdefault("SEED_AUDITOR_PASSWORD", "Auditor@123")
os.environ.setdefault("SEED_CITIZEN_PASSWORD", "Citizen@123")
