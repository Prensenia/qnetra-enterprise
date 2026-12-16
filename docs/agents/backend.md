# Backend agent rules

Work only in `backend/`. Read `AGENTS.md`, `docs/ARCHITECTURE.md` and
`docs/PROJECT_STATE.md` before you touch the audit chain, the evidence store or
the Section 63 export.

- Stack: FastAPI, Python 3.12, Postgres 16, SQLAlchemy, Alembic. Neo4j is optional.
- Postgres is the truth. Read cases and audit rows from the database, not from a
  process cache. One writer per case goes through `locked_case`.
- Never rewrite the audit chain. Append only. Never update or delete an evidence
  row. Never rewrite or delete a migration that ran; add a new migration.
- Store UTC in the database. Do not log secrets or return a password field.
- Every private route names its caller (`Depends`, `Header` or upload token) and
  checks case scope through `assert_case_access`.
- Every function gets a short comment that says why it exists. Smallest change.
- Checks from the repo root (venv `.venv`, Postgres on localhost):

```bash
./.venv/Scripts/python.exe -m ruff check backend
./.venv/Scripts/python.exe -m ruff format --check backend/app backend/tests
cd backend && ../.venv/Scripts/python.exe -m pyright
cd backend && ../.venv/Scripts/python.exe -m pytest tests -q
```

Paste the output in the reply. A skipped DB test does not prove the path.
