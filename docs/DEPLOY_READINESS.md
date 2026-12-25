# Deploy readiness (2026-12-23)

Current live path: **Render** (backend) + **Vercel** (frontend). The older Fly.io path is optional and is not in use.

## Live endpoints

| Part | URL | State |
|---|---|---|
| Backend API | `https://qnetra-api.onrender.com` | Live build includes Wave A-E (checked 2026-12-16). Health returns 200. Postgres connected. Database name: `qnetra_dev`. |
| Frontend | `https://qnetra-enterprise.vercel.app` | Vercel production deployment Ready (checked 2026-12-16). Built with `NEXT_PUBLIC_API_URL=https://qnetra-api.onrender.com`. Demo sign-in returns 200 only while demo mode is enabled; production defaults to off since round 7. |
| Database | Neon Postgres (project `qnetra`, AWS Singapore region) | Connected. Replaced the expiring Render free Postgres (checked with the 2026-12-25 audit wave). The Neon free plan holds 0.5 GB in total, so keep uploads small. |

Fly.io (`qnetra-api-bom.fly.dev`) is an older optional path. Do not use it for the live demo.

## Known limits of the free Render plan

- **Evidence files on disk are not persistent.** The free plan has no persistent disk. Uploads still write a blob to local disk at `EVIDENCE_DIR`, which can disappear when the service restarts or redeploys. To keep the bytes, set `EVIDENCE_STORAGE=db` (and run migration `0016_evidence_blobs`). With that setting, each upload also writes one row to the `evidence_blobs` table in Postgres (Neon/Render DB) in the same transaction as the evidence row. Download and the Section 63 export read the disk blob first and fall back to the Postgres copy. The bytes are always re-hashed and compared with `server_sha256`, exactly as before. With the default (`EVIDENCE_STORAGE` unset or `disk`), only the disk copy is written (local dev and tests). Older disk-only rows with no `evidence_blobs` row keep the same clear 409 message when the disk file is gone. **Neon free plan holds 0.5 GB of storage in total**, so keep uploads small and do not store large media in this table.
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
| `APP_ENV` | Environment name, for example `production`. Demo sign-in is on in non-production; production with no `runtime_settings` row defaults to off since round 7. |
| `HOSTING_LOCATION` | The storage region printed on the Section 63(4) certificate. No default exists: unset, the certificate makes no hosting-region claim. The live database is Neon Postgres in AWS Singapore, so set it to that (or wherever the data actually lives) before relying on the certificate. |
| `EVIDENCE_DIR` | Directory for stored evidence blobs. On the free Render plan this is not persistent. |
| `EVIDENCE_STORAGE` | Set to `db` to also store each evidence blob in Postgres table `evidence_blobs` (migration `0016_evidence_blobs`). Default `disk` for local dev and tests. Requires Neon/Render DB space: the Neon free plan has 0.5 GB in total. |
| `LLM_ENABLED` | Keep `false` (the default). Model calls are off. No local model. |
| `SEED_ADMIN_EMAIL`, `SEED_DEMO_USERS` | Demo account seeding. Demo logins currently return 200. |

Optional, for BYOK chain address lookups. A key can also be saved in the UI (`/officer/settings/api-keys`), where it is encrypted in the database and shown only masked. **Keyless lookups work without any key:** Ethereum uses Ethplorer public (`apiKey=freekey`), TRON uses TronGrid public with one Tronscan public backup call on a 429 or 5xx. Bitquery stays key-only. Each adapter waits at least 1 second between its own calls and does not retry in a loop; an HTTP 429 returns `error: "rate_limited"` with an `HTTP 429` detail. A saved or env key overrides the public source (`key_source` is `env` or `stored`; public results show `key_source: "public"`). **These onchain keys are not set on Render at present:** `ETHERSCAN_API_KEY`, `TRONGRID_API_KEY`, `BITQUERY_API_KEY`, `BITQUERY_URL`.

| Variable | Purpose |
|---|---|
| `ETHERSCAN_API_KEY` | Ethereum address token transfers. When absent, Ethplorer public is used. |
| `TRONGRID_API_KEY` | TRON / TRC-20 address transfers. When absent, TronGrid public is used with Tronscan public backup. |
| `BITQUERY_API_KEY` | Multi-chain transfer queries. No key means `no_key`; there is no public fallback. |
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

The latest migration is `0016_evidence_blobs` (table `evidence_blobs`). Never edit or delete a migration that has run.

## Live Render environment (checked 2026-12-23)

These variables are set on the live Render backend: `APP_ENV`, `AUDIT_HMAC_KEY`, `CORS_ORIGINS`, `CREDENTIAL_ENCRYPTION_KEY`, `DATABASE_URL`, `EVIDENCE_DIR`, `JWT_SECRET_KEY`, `WEB_CONCURRENCY`. These onchain provider variables are **not** set on Render: `ETHERSCAN_API_KEY`, `TRONGRID_API_KEY`, `BITQUERY_API_KEY`, `BITQUERY_URL`. Onchain lookups still return live data on Render through Ethplorer public (Ethereum) and TronGrid public (TRON). `EVIDENCE_STORAGE` is not set yet; set it to `db` on Render to turn on Postgres evidence storage (this needs a manual Render deploy after the migration `0016_evidence_blobs` ships).

## Deploy state (2026-12-16)

- `overhaul` was pushed and merged into `main` at `6c71e55`.
- Vercel production is Ready.
- Render was deployed by manual deploy. **Render auto-deploy is off.** After each push to `main`, run a manual deploy in Render.
- Live URLs: `https://qnetra-api.onrender.com` and `https://qnetra-enterprise.vercel.app`.
- Live checks passed on 2026-12-16:
  - `POST /api/auth/login` returns 200.
  - `GET /api/v1/settings/chain-keys` returns 401 without a token and 200 with a token.
  - The investigate page correlation panel calls `POST /api/v1/correlate/p2p` with 200 and shows a 90/100 HIGH candidate marked `HYPOTHESIS — NOT PROOF`.
  - The API keys page shows the Blockchain Data Providers (BYOK) section.
  - The citizen helpdesk step 3 shows the privacy notice.
  - `POST /api/report/sec63-pdf` returns 200, a 9,069-byte PDF named `CP-CYBER-2026-001_sec63_dossier.pdf`.

## Build state (local, 2026-12-16)

- `frontend`: `npm run typecheck`, `npm run lint`, `npm run build` all exit 0.
- `backend`: full pytest passes (count in the final report), ruff, and type checks pass in Overseer.
- Live backend health: 200. Demo logins: 200 while demo mode was enabled (production default is off since round 7). Production frontend: rebuilt with the Render API URL.

## Open blockers and follow-ups

1. **Live database is Neon Postgres (AWS Singapore).** The Render free Postgres was replaced before its 14 Jan 2027 expiry; data is therefore not India-localised today. Keep the Neon free 0.5 GB limit in mind. Do not enter real complainant data on the free deployment.
2. **Evidence volume is not persistent on the free plan.** Evidence files can vanish on restart or redeploy. Set `EVIDENCE_STORAGE=db` on Render so uploads keep a Postgres copy in `evidence_blobs`; without it, a disk-only row still returns 409 after a redeploy. Keep an eye on the Neon free 0.5 GB limit. Do not use the free deployment as a system of record.
3. **Demo data only.** Do not enter real complainant data or real evidence.
4. **Render auto-deploy is off.** After each push to `main`, run a manual deploy in Render. The live backend does not update on its own.
5. **Wave E UI browser check passed on the overhaul build (local, 2026-12-15).** On `http://127.0.0.1:3100` with the overhaul API on `127.0.0.1:8001`: the correlation panel called `POST /api/v1/correlate/p2p` with 200 and showed a 90/100 candidate; the chain key page listed providers (`GET` 200), saved a test key (`PUT` 200, masked only) and removed it (`DELETE` 200); the citizen privacy notice showed on helpdesk step 3. Sample CSV ingest (`POST /api/v1/ingest/batch` 200) followed by `POST /api/report/sec63-pdf` returned a 9,134-byte PDF (200) and the Download PDF link created `CP-CYBER-2026-001_sec63_dossier.pdf`.
