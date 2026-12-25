# Deploy — Q-Netra

Nothing here has been run. This is the checklist for the first deploy. Do not run
`fly deploy` or a Vercel production deploy until Pranshu says yes.

Target: API on Fly.io in Mumbai (`bom`), Postgres in the same region, frontend on
Vercel. This is the optional future path; it has not been run. The current live
path is Render (API) + Vercel with the database on Neon, AWS Singapore — see
`docs/DEPLOY_READINESS.md`. Whatever the platform, the Section 63 certificate
prints the region from `HOSTING_LOCATION` only, so set it to wherever the data
actually lives and never assume India.

## 0. What must be true first

```bash
cd backend && ../.venv/Scripts/python.exe -m ruff check . \
  && ../.venv/Scripts/python.exe -m pyright \
  && POSTGRES_HOST=localhost ../.venv/Scripts/python.exe -m pytest tests -q
cd ../frontend && npx tsc --noEmit && npx knip && npm run build
cd .. && gitleaks dir . --config .gitleaks.toml --redact
```

A failed build or a secret in the tree stops the deploy.

## 1. Names and places

| thing | value |
|---|---|
| Fly app (API) | `qnetra-api-bom` |
| Fly region | `bom` (Mumbai) |
| Fly Postgres cluster | `qnetra-db-bom`, region `bom` |
| Volume for evidence | `qnetra_data` mounted at `/data` |
| Vercel project | `qnetra-enterprise` |
| API URL used by the frontend | `https://qnetra-api-bom.fly.dev` |
| Frontend URL | the Vercel production domain (custom domain: to be confirmed) |

## 2. Backend env

Set with `fly secrets set NAME=value`. Never in a file that is committed.

| name | what it is for |
|---|---|
| `DATABASE_URL` | Postgres connection string. `fly postgres attach` sets it. |
| `HOSTING_LOCATION` | The storage region printed on the Section 63(4) certificate. Required for any regional claim: unset, the certificate states that no hosting-region claim is made. Set it to the real region (today: Neon Postgres, AWS Singapore). |
| `JWT_SECRET_KEY` | Signs session tokens. Production refuses to boot without a unique value. |
| `AUDIT_HMAC_KEY` | Signs the audit chain HMAC. Production refuses to boot without it. |
| `CREDENTIAL_ENCRYPTION_KEY` | Encrypts provider keys stored in Postgres (BYOK). Production refuses to boot without it. |
| `TRUSTED_PROXY_CIDRS` | Set in `fly.toml` to loopback + `fdaa::/16`. Change only if the proxy changes. |
| `CORS_ORIGINS` | Comma-separated frontend origins. Default contains the Vercel domain; add the custom domain. |
| `POSTGRES_PASSWORD` | Only if you compose the URL from `POSTGRES_*` instead of `DATABASE_URL`. |
| `ETHERSCAN_API_KEY` | Optional. Without it, on-chain lookups report "unavailable". |
| `ALCHEMY_RPC_URL` | Optional, same rule. |
| `TRONGRID_API_KEY` | Optional, same rule. |
| `GROQ_API_KEY` / `GEMINI_API_KEY` / `OPENAI_API_KEY` | Optional. The citizen helper falls back to the rule-based reply. |
| `MAX_UPLOAD_MB` | Upload cap, default 25. |
| `QNETRA_USE_NEO4J` | Leave unset. Graph reads fall back to case data. |
| `DEMO_LOGIN_ENABLED` | Optional. `1` forces demo mode on (the explicit override for a live showcase). Production with no `runtime_settings.demo_login_enabled` row defaults to OFF; an admin turns it on with `PUT /api/v1/auth/demo-mode` body `{"enabled": true}`. Demo sessions read `is_demo` rows only and are refused on every write route. |

Already in `fly.toml` `[env]`: `APP_ENV=production`, `TZ=Asia/Kolkata`,
`AWS_REGION=ap-south-1`, `EVIDENCE_DIR=/data/evidence`, `TRUSTED_PROXY_CIDRS`.

## 3. Frontend env

Vercel → Project → Settings → Environment Variables. `NEXT_PUBLIC_*` is baked in at
build time: a wrong value needs a rebuild, not a restart.

| name | value and purpose |
|---|---|
| `NEXT_PUBLIC_API_URL` | `https://qnetra-api-bom.fly.dev` |
| `NEXT_PUBLIC_DEMO_MODE` | Leave unset. Not read by the frontend at `25a1b4c`; demo mode uses the server runtime switch. |

## 4. Commands, in order

```bash
# 1. Log in
fly auth login
vercel login

# 2. Database, once
fly postgres create --name qnetra-db-bom --region bom
fly postgres attach qnetra-db-bom --app qnetra-api-bom   # sets DATABASE_URL

# 3. App, once
cd backend
fly apps create qnetra-api-bom
fly volumes create qnetra_data --region bom --size 10 --app qnetra-api-bom

# 4. Secrets (values are never written here)
fly secrets set JWT_SECRET_KEY=... AUDIT_HMAC_KEY=... CREDENTIAL_ENCRYPTION_KEY=... CORS_ORIGINS=https://<vercel-domain> --app qnetra-api-bom

# 5. Deploy the API
fly deploy --app qnetra-api-bom
fly logs --app qnetra-api-bom          # watch the release step, not only the build

# 6. Frontend
cd ../frontend
vercel link
vercel env add NEXT_PUBLIC_API_URL production
vercel --prod
```

## 5. Smoke test after deploy

Run each line and keep the answer.

```bash
curl -s https://qnetra-api-bom.fly.dev/health
# expect status ok, database.connected true, and no "error" field

TOKEN=$(curl -s -X POST https://qnetra-api-bom.fly.dev/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@cybernautics.in","password":"<the real password>"}' | jq -r .access_token)

curl -s https://qnetra-api-bom.fly.dev/api/v1/cases/CYB-2026-089/graph \
  -H "Authorization: Bearer $TOKEN" | jq '.nodes | length'          # expect 14

curl -s https://qnetra-api-bom.fly.dev/api/v1/cases/CYB-2026-089/audit-trail \
  -H "Authorization: Bearer $TOKEN" | jq '.chain'                   # expect "server"

curl -s -o /dev/null -w '%{http_code}\n' -X POST \
  https://qnetra-api-bom.fly.dev/api/report/sec63-pdf \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"case_id":"CYB-2026-089"}'                                   # expect 409, no evidence yet

# an auditor token must be refused on the same route                # expect 403
# /health must report ok for database, evidence, migrations and llm
```

Then open the frontend URL, sign in, open `CP-CYBER-2026-001`, and confirm the
audit panel says the server chain was recomputed.

## 6. Rollback

- API: `fly releases --app qnetra-api-bom`, then `fly deploy --image <previous image>`.
  A rollback does not undo a migration; migrations here are additive only.
- Frontend: Vercel → Deployments → the previous one → "Promote to Production".
- Evidence: lives on the `qnetra_data` volume. Do not destroy the app or the volume
  while evidence exists.

## 7. Backup and restore

- Evidence storage: keep `EVIDENCE_DIR` on a separate volume from the app and
  database. For production, use an S3-compatible bucket in India with object
  lock (governance or compliance mode) on the evidence prefix, so a stored blob
  cannot be overwritten or deleted inside the retention window. Locally the app
  marks each content-addressed blob read-only after the first write as a WORM
  stand-in; that is a local guard, not a substitute for bucket object lock.
- Backup: `scripts/backup.sh` dumps Postgres with `pg_dump` (or through the
  Compose container) and archives the evidence volume, timestamped, into
  `BACKUP_ROOT`. The default is `../qnetra-backups`, outside the repo. Each
  backup folder carries `SHA256SUMS` for the dump and evidence archive.
- Restore: `scripts/restore.sh --yes <backup-folder>` verifies `SHA256SUMS`,
  restores the dump and, when present, the evidence archive. It refuses to run
  without `--yes`. Add `--database <name>` to restore into a scratch database
  for a drill; add `--evidence <dir>` to restore the archive elsewhere first.
- After a restore, run the Section 63 export check on one case: every blob must
  re-hash to its `evidence_files.server_sha256` or the export refuses.
- The `fly.toml` volume comment names the same backup path and the volume
  ownership (`uid 10001:10001`, user `qnetra`). A volume is not a backup: copy every backup folder
  to object storage that stays in India.
- Monthly drill: restore the newest dump into `qnetra_restore_drill`, count
  `cases` and `audit_logs`, then drop the scratch database.

## 8. Open questions before the first deploy

- The seeded accounts use demo passwords. Rotate them, or delete the seed users.
- `NEXT_PUBLIC_API_URL` must be set before the frontend build, or the app talks to
  `localhost:8000`.
- Neo4j is off on the deploy. The graph screens read from the case data.
