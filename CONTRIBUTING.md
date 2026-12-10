# Contributing to Q-Netra

Short version: read `AGENTS.md`, make the smallest change, run the checks, commit
with a Conventional Commit message. Do not push unless you were asked.

## Run it

```bash
# 1. Postgres (and Neo4j if you need the graph)
cp .env.example .env        # then set POSTGRES_PASSWORD and NEO4J_PASSWORD
docker compose up -d postgres

# 2. Backend  (http://127.0.0.1:8000)
cd backend
../.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Frontend (http://127.0.0.1:3000)
cd frontend
npm install
npm run dev
```

Migrations and the seed data run at app start. A fresh database gets the demo
cases (`CYB-2026-089`, `CYB-2026-094`, `CP-CYBER-2026-001`).

## Test it

```bash
cd backend
../.venv/Scripts/python.exe -m pytest tests -q        # needs Postgres on localhost
cd ../frontend
npx tsc --noEmit && npx knip && npm run build
```

`pytest` skips the database tests when Postgres is down. A green run with skips
does not prove the export path.

## Check it

```bash
cd backend
../.venv/Scripts/python.exe -m ruff check .
../.venv/Scripts/python.exe -m ruff format --check app tests
../.venv/Scripts/python.exe -m pyright
../.venv/Scripts/python.exe -m pyright -p pyright-strict.json
../.venv/Scripts/python.exe -m vulture app tests --min-confidence 80

# every hook at once
pip install pre-commit && pre-commit run --all-files

# secrets
gitleaks dir . --config .gitleaks.toml --redact
```

## Commit it

The `commit-msg` hook refuses anything that is not a Conventional Commit. Turn it
on once per clone:

```bash
git config core.hooksPath .githooks
```

```
fix(backend): refuse an export when the stored blob changed
feat(frontend): add the case empty state
test: cover the intake rate limit
docs: record the new counts
```

One logical change per commit. The body says **why**, not what. Never commit
`.env`, evidence blobs or a rewritten migration.
