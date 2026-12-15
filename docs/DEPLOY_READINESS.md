# Deploy readiness (2026-12-16)

Current live path: **Render** (backend) + **Vercel** (frontend). The older Fly.io path is optional and is not in use.

## Live endpoints

| Part | URL | State |
|---|---|---|
| Backend API | `https://qnetra-api.onrender.com` | Health returns 200. Postgres connected. Database name: `qnetra_dev`. |
| Frontend | `https://qnetra-enterprise.vercel.app` | Rebuilt with `NEXT_PUBLIC_API_URL=https://qnetra-api.onrender.com`. Demo logins return 200. |
| Database | Render Postgres (free plan) | Connected. **The free database expires on 14 Jan 2027.** Before that date, upgrade it or move to another free Postgres. |

Fly.io (`qnetra-api-bom.fly.dev`) is an older optional path. Do not use it for the live demo.

## Known limits of the free Render plan

- **Evidence files are not persistent.** The free plan has no persistent disk. Evidence blobs are stored on local disk at `EVIDENCE_DIR`. They can disappear when the service restarts or redeploys. A database row can then point to an evidence file that no longer exists. The export path must refuse a missing or mismatched file.
- **Treat all case data as demo data only.** Do not enter real complainant data, real case records or real evidence on the free deployment.
- The free service sleeps after idle time. The first request after sleep can be slow. The frontend API client has explicit timeouts and shows a retry on a failed call.
- The free Postgres database expires on **14 Jan 2027**. Upgrade or migrate before then, or the backend loses its database.

## Required backend environment variables

Set these on Render (or in `.env` for local work). Never commit values.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` or `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Postgres connection. Render normally supplies `DATABASE_URL`. Local `.env` uses the `POSTGRES_*` names. |
| `JWT_SECRET_KEY` | Signs session tokens. Production refuses to start with the demo value. |
| `AUDIT_HMAC_KEY` | Keyed HMAC for the audit chain. Rows written with the key verify as keyed; older rows are checked by link and digest only. |
| `CREDENTIAL_ENCRYPTION_KEY` | Fernet key that encrypts stored BYOK model and chain provider keys. Without it, saving a key fails with 503. |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins. Must include `https://qnetra-enterprise.vercel.app`. |
| `APP_ENV` | Environment name, for example `production`. |
| `EVIDENCE_DIR` | Directory for stored evidence blobs. On the free Render plan this is not persistent. |
| `LLM_ENABLED` | Keep `false` (the default). Model calls are off. No local model. |
| `SEED_ADMIN_EMAIL`, `SEED_DEMO_USERS` | Demo account seeding. Demo logins currently return 200. |

Optional, for BYOK chain address lookups. A key can also be saved in the UI (`/officer/settings/api-keys`), where it is encrypted in the database and shown only masked. With no key, lookup is off.

| Variable | Purpose |
|---|---|
| `ETHERSCAN_API_KEY` | Ethereum address token transfers. |
| `TRONGRID_API_KEY` | TRON / TRC-20 address transfers. |
| `BITQUERY_API_KEY` | Multi-chain transfer queries. |
| `BITQUERY_URL` | Optional Bitquery endpoint override. |

## Required frontend environment variable

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | `https://qnetra-api.onrender.com` (set in Vercel, then rebuild). |

## Migrations

The backend uses Alembic. Run migrations from `backend/` before starting a new backend build.

```bash
cd backend
../.venv/Scripts/python.exe -m alembic upgrade head
```

The latest migration is `0009_chain_provider_keys` (table `chain_provider_keys`). Never edit or delete a migration that has run.

## Build state (local, 2026-12-16)

- `frontend`: `npm run typecheck`, `npm run lint`, `npm run build` all exit 0.
- `backend`: full pytest passes (count in the final report), ruff, and type checks pass in Overseer.
- Live backend health: 200. Demo logins: 200. Production frontend: rebuilt with the Render API URL.

## Open blockers and follow-ups

1. **Render free Postgres expires on 14 Jan 2027.** Upgrade or migrate before that date.
2. **Evidence volume is not persistent on the free plan.** Evidence files can vanish on restart or redeploy. The Section 63 export can then fail for affected cases. Do not use the free deployment as a system of record.
3. **Demo data only.** Do not enter real complainant data or real evidence.
4. **GitHub push is not done.** Commits are local on branch `overhaul`. No credentials are available, and no push was requested.
5. **Wave E UI is not device-tested.** The correlation panel and chain key page pass typecheck, lint and build. They were not clicked through in a browser on this pass.
