# Q-Netra Backend Audit — 2026-12-10

Scope: `backend/` (FastAPI, SQLAlchemy, Alembic, Neo4j), plus `docker-compose.yml`,
`backend/fly.toml`, `backend/Dockerfile`, `.env.example`. Read-only audit.
No code was changed. No test suite exists in the repo, so no execution was used to
confirm behaviour; every finding below is read from the source.

`HANDOFF.md` was absent when this audit started and appeared in the working tree part
way through (it is untracked, `git status`). I then read it: it confirms the stack,
the run steps and that the backend is **not deployed yet**. It also points at
`docs/STATUS.md` and `docs/AUDIT_2026-12-10.md`; per the task rules I did **not** read
either, and I make no finding that depends on them. Its claim that a 2026-12-10 audit
is "fixed and re-tested, 37/37" is not evidence for anything below — every finding
here was re-derived from the source as it stands now.

## Findings

| # | Severity | Area | File:line | One-line summary |
|---|---|---|---|---|
| F-01 | Critical | Data | `backend/app/routers/citizen.py:126` | Case id from `len(CASES)` — collides under load and overwrites another victim's case |
| F-02 | Critical | Data | `backend/app/store.py:93` | Whole-case JSON read-modify-write with no lock or transaction — lost updates |
| F-03 | Critical | Audit | `backend/app/store.py:204` | Audit digest omits timestamp, id and role — trail can be re-timed without detection |
| F-04 | Critical | Legal | `backend/app/routers/reporting.py:46,152` | Any staff member can mint a Sec 63(4) court dossier for invented evidence and a hardcoded risk score |
| F-05 | High | Config | `.env.example:1-4` | Shipped defaults make `APP_ENV=production` refuse to boot; `[TEMPLATE]` line is not valid env syntax |
| F-06 | High | Auth | `backend/app/auth.py:36` | Users are cached at import — role changes and deletions never take effect |
| F-07 | High | Auth | `backend/app/auth.py:75-86` | API keys stored and returned in plaintext, no index, no expiry, no scope |
| F-08 | High | Auth | `backend/app/routers/citizen.py:178,212` | `upload_token` never expires and is never rotated — permanent write access to a case's evidence ledger |
| F-09 | High | Auth | `backend/app/routers/reporting.py:46`, `cases.py:99` | Read-only auditor role can generate and export court PDFs |
| F-10 | High | Audit | `backend/app/routers/reporting.py:182,198` | `report_id = RPT-<case_id>` plus `merge` overwrites the record of every earlier export |
| F-11 | High | Audit | `backend/app/routers/cases.py:104` | Export is audited before it is generated, and without the PDF hash |
| F-12 | High | Audit | `models.py:66,78`, `citizen.py:236` | Two parallel audit tables, one unchained; `client_ip` hardcoded to `0.0.0.0` |
| F-13 | High | Audit | `store.py:204` vs `citizen.py:233` vs `reporting.py:206` | Mixed timestamp formats stored as `String` and sorted as text — trail order is wrong |
| F-14 | High | Authz | `backend/app/routers/forensics.py:37,111` | Any authenticated user, including a citizen, can enumerate wallets and case ids across all cases |
| F-15 | High | Evidence | `backend/app/routers/citizen.py:228-239` | Uploaded evidence bytes are discarded; only hashes are kept |
| F-16 | High | Data | `backend/app/vasp_intel.py:20-25` | Unknown VASP label is silently attributed to CoinDCX, including FIU registration |
| F-17 | High | Testing | whole repo | No tests at all; `pytest` is in requirements but no test file exists |
| F-18 | Medium | Auth | `backend/Dockerfile` CMD, `routers/auth.py:26` | `--forwarded-allow-ips='*'` lets a client spoof its IP and defeat the login throttle |
| F-19 | Medium | API | `backend/app/routers/citizen.py:124` | Public case intake has no auth, no rate limit and no body size limit |
| F-20 | Medium | API | `backend/app/routers/ingest.py:88` | Webhook appends unbounded nodes and edges to a case with no cap |
| F-21 | Medium | API | `cases.py:112`, `reporting.py:126` | Unbounded `base64.b64decode` + `ImageReader` on client data — memory and decompression bomb |
| F-22 | Medium | API | `cases.py:151`, `reporting.py:220` | `case_id` from the path is written into `Content-Disposition` unescaped |
| F-23 | Medium | API | `backend/app/routers/citizen.py:34-39` | Client-supplied `history` is trusted, so a caller can inject a `system` message |
| F-24 | Medium | Data | `backend/app/routers/ingest.py:29,44` | `case_id` defaults to a seeded case, so a machine ingest with no case writes into `CYB-2026-089` |
| F-25 | Medium | Schema | `backend/alembic/versions/0001_initial_schema.py:20-115` | All timestamps are `String`; no foreign keys; no index or unique constraint on `api_keys.key` |
| F-26 | Medium | Data | `backend/app/store.py:9-10` | Migrations and user seeding run at module import — DB is mandatory to import the app |
| F-27 | Medium | Config | `config.py:60-64`, `docker-compose.yml:6,14,20` | DB and Neo4j passwords hardcoded as defaults; data ports published on all interfaces |
| F-28 | Medium | API | `backend/app/routers/health.py:11-24` | `/health` returns the raw driver exception, which can contain host and user |
| F-29 | Low | API | `backend/app/routers/onchain.py:6` | `/api/v1/onchain/enrich/{address}` has no authentication |
| F-30 | Low | Auth | `auth.py:48,69`, `settings.py:9` | `require_role` and `require_admin` are dead code; admin role list duplicated in two places |
| F-31 | Low | API | `models.py:23,36` | Mutable dict/list defaults on Pydantic models |
| F-32 | Low | Perf | `cases.py:59`, `dashboard.py:20` | Full scan of every case for correlations and triage stats |
| F-33 | Low | API | `cases.py:26,33` | Audit endpoints return every entry with no pagination or size limit |
| F-34 | Low | Authz | `backend/app/routers/cases.py:17` | A citizen cannot open the graph of their own case (403) |
| F-35 | Low | API | `auth.py:83` | `one_or_none()` on `api_keys` raises 500 if a duplicate key row ever exists |
| F-36 | Low | Auth | `routers/auth.py:24` | Login throttle is per process and resets on restart |
| F-37 | Low | API | `routers/auth.py:47`, `citizen.py:124` | No maximum length or format validation on email, password or free-text fields |

**Totals: 4 critical, 13 high, 11 medium, 9 low.**

---

## Critical

### F-01 — Citizen case id is derived from the number of cases in memory
`backend/app/routers/citizen.py:126`

```python
case_id = f"CYB-2026-{100 + len(CASES)}"
```

**What is wrong.** The id is a function of how many cases exist right now. Two
victims who submit at the same time both read `len(CASES) == N` and both get the
same id. `save_case()` then upserts on `case_id`, so the second complaint silently
replaces the first. The id is also reused if any case is ever removed.

**Why it matters.** This is victim data loss and cross-victim contamination: victim
B's statement, UTRs and evidence hashes end up under victim A's case number, and
A's case is gone. In court the case id would point to the wrong person's evidence.

**Fix.** Mint the id from a database sequence or `uuid4()` at insert time, and set
the human-readable `CYB-2026-NNN` from that sequence. Make `case_id` a primary key
insert that fails on conflict instead of upserting.

### F-02 — Case state is a whole-JSON read-modify-write with no lock
`backend/app/store.py:93` (`save_case`), used by `ingest.py:78,120` and `citizen.py:180`

**What is wrong.** `CASES` is a process-local dict of whole case documents. Every
ingest, webhook and citizen submission reads the dict, appends to `nodes`/`edges`
in place, then rewrites the entire JSON text column. There is no row lock, no
`SELECT ... FOR UPDATE`, no optimistic version check and no surrounding
transaction. `add_audit` has a `threading.Lock`; `save_case` does not.

**Why it matters.** Two concurrent ingest requests for the same case lose one
whole set of rows while the audit log records both as ingested. That is a
half-failed write on the evidence record — exactly the class of defect that breaks
chain of custody. It is also unrecoverable: the lost rows were never written.

**Fix.** Store nodes and edges as rows (or version the case document) and write in
one transaction with `SELECT ... FOR UPDATE` on the case row. Append the audit
entry in the same transaction as the case change.

### F-03 — Audit digest does not cover the timestamp, the entry id or the role
`backend/app/store.py:204`

```python
"payload_sha256": sha256(f"{case_id}{user_email}{action}{details}{prev}")
```

**What is wrong.** The hash covers only case id, actor email, action, details and
the previous digest. `timestamp_utc`, `id` and `role` are stored next to the hash
but are not hashed. Nothing in the system recomputes or verifies the chain
server-side (`/cases/{id}/audit` only lists rows).

**Why it matters.** Anyone with database write access can change when an action
happened, or reorder entries, without breaking a single hash. The claim in the
README and in the dossier that the trail is tamper-evident is therefore false for
the field a court cares about most: time. Changing the role also rewrites history
invisibly.

**Fix.** Hash a canonical JSON of every stored field including `timestamp_utc`,
`id` and `role`, and add a `prev_hash` + `payload_sha256` verification endpoint
that recomputes the whole chain and reports the first bad index.

### F-04 — The Section 63(4) dossier certifies caller-supplied evidence
`backend/app/routers/reporting.py:46` (endpoint), `:152` (risk), `:120-124` (hash table)

**What is wrong.** `Sec63Request` takes `case_id`, `files[].sha256`, `risk` and
`dilution` from the request body. `case_id` is never checked against the case
store, and the SHA-256 values are only format-checked, never matched to
`evidence_files` rows. When `risk` is empty the PDF prints a fixed
`Risk score 70/100 (CRITICAL)` with four fixed reasons. Any staff token — including
a read-only auditor — produces a signed-looking Part A / Part B certificate.

**Why it matters.** This generates a court document that asserts hashes of
electronic evidence that may never have existed in this system, and a risk finding
that no computation produced. That is the single most dangerous endpoint in the
product: it manufactures the evidentiary record.

**Fix.** Drop `files`, `risk` and `dilution` from the request and read them from
`evidence_files` and the case document by `case_id`. Reject unknown `case_id` with
404. Never emit a default risk score; emit "no analysis performed" instead.

---

## High

### F-05 — Default env file breaks boot and is not valid env syntax
`.env.example:1-4`, `backend/app/config.py:36-40,72-80`

**What is wrong.** `[TEMPLATE]` on line 1 is not a `KEY=value` line, so a compose
`env_file` reader and some `python-dotenv` versions reject it. Line 1 also sets
`APP_ENV=production` while line 4 sets
`JWT_SECRET_KEY=cybernautics-qnetra-super-secret-jwt-key-2026`, which is exactly
`_DEFAULT_JWT_SECRET`. `config.py:72-80` therefore raises at import, so the
`cp .env.example .env` path in `README.md` can never boot. The real untracked
`.env` on this laptop uses the same public secret (with `APP_ENV=development`), so
every local token is signed with a key that is in the repo.

**Why it matters.** The documented first-run path fails, and the way people will
"fix" it is by deleting the production guard or keeping the public secret.

**Fix.** Remove `[TEMPLATE]`. Leave `JWT_SECRET_KEY=` empty in the example and set
`APP_ENV=development` for local. Document `openssl rand -hex 32` for the Fly secret.

### F-06 — The user table is cached in memory at import
`backend/app/auth.py:36`, `backend/app/store.py:11-20`

**What is wrong.** `USERS` is built once, at import, from a `select(UserRow)`. The
comment at `auth.py:38-40` claims the role comes from the account store "so a
downgrade or a deletion takes effect on the next request". It does not — the dict
is the store. Only `register()` writes to it. Deleting a row from `users`, or
changing `role`, leaves the account fully usable with its old role until restart.

**Why it matters.** There is no revocation path. A dismissed officer keeps write
access to every case for the life of the process. It also diverges across
processes, which `fly.toml:14-16` acknowledges instead of fixing.

**Fix.** Look the user up in Postgres on every request (one indexed primary-key
read, cheap) and delete the module-level cache.

### F-07 — API keys are plaintext, unindexed and never expire
`backend/app/auth.py:75-86`, `backend/app/routers/settings.py:20-22`, `models.py:96-102`

**What is wrong.** `ApiKeyRow.key` stores the raw key. `_check_api_key` compares it
with `filter(ApiKeyRow.key == raw_key)`, which is a normal SQL equality (not
constant time) over a column with no index and no unique constraint.
`GET /settings/api-keys` returns every key value. There is no expiry, no scope and
no `last_used_at`.

**Why it matters.** A read of the `api_keys` table, a DB backup, or one response to
an admin's browser hands over machine credentials that can ingest evidence into any
case. There is no way to bound the damage or to audit which key did what — the
audit actor is `api-key:<name>`, not the key id.

**Fix.** Store `sha256(key)` only, index and unique it, show the plaintext once at
creation. Add `expires_at`, `scopes` and `last_used_at`, and compare with
`hmac.compare_digest`.

### F-08 — The evidence upload token never expires
`backend/app/routers/citizen.py:178` (creation), `:212-217` (check)

**What is wrong.** `secrets.token_urlsafe(24)` is generated once per case, stored in
the case JSON forever, and accepted forever. It is compared with
`hmac.compare_digest`, which is correct, but there is no TTL, no single use and no
rotation.

**Why it matters.** The token is the only credential for an anonymous complainant.
Once it leaks (screenshot, shared link, the frontend storing it), anyone can attach
arbitrary files to that case's custody record indefinitely — including years later,
after the dossier was filed.

**Fix.** Store `upload_token_hash` plus `expires_at` (hours, not days), rotate on
each successful upload or allow one upload per token, and record which token was
used in the audit entry.

### F-09 — A read-only role can produce court documents
`backend/app/routers/reporting.py:46`, `backend/app/routers/cases.py:99`

**What is wrong.** `sec63_pdf` and `export_pdf` depend on `require_staff`, which
only rejects `citizen`. `is_read_only()` knows about `auditor` but these two
endpoints never call it. Both endpoints write audit rows and generate a dossier.

**Why it matters.** Separation of duty is a stated product claim (README, demo
script: "the auditor verifies everything and dispatches nothing"). An auditor can
produce a Section 63(4) certificate, and it will carry `Generated by: auditor@...`
on its face.

**Fix.** Use `require_writer` for both, or add an explicit
`require_role("lead investigator", ...)` allowlist.

### F-10 — Re-export destroys the earlier export record
`backend/app/routers/reporting.py:182,198`

**What is wrong.** `report_id = f"RPT-{req.case_id}"` is one row per case, and the
write is `db.merge(...)`. A second export for the same case overwrites
`pdf_sha256` and `generated_at_ist`.

**Why it matters.** The ledger can no longer prove which PDF was produced when. If
a dossier was filed and later re-exported with different inputs, the original hash
is gone — the exact question a court or an opposing expert will ask.

**Fix.** Use a fresh `report_id` (`RPT-<case_id>-<uuid>` or an incrementing
sequence) and insert, never merge. Keep the row immutable.

### F-11 — Export is audited before it happens, and without the artifact hash
`backend/app/routers/cases.py:104`

**What is wrong.** `add_audit(..., "EXPORT_PDF", "Forensic dossier generated")` runs
before `canvas.Canvas` is created. If PDF generation then fails, the ledger says a
dossier was exported. The entry also contains no hash of the PDF bytes, unlike
`reporting.py` which does compute `pdf_hash`.

**Why it matters.** The audit trail contradicts reality on failure, and the dossier
that leaves the building cannot be tied to any ledger entry.

**Fix.** Generate first, then hash the bytes, then write one audit entry
`details=f"sha256={pdf_hash}"`, and only return the file after the commit.

### F-12 — Two audit tables, one of them unchained, and a fake client IP
`backend/app/models.py:66` (`AuditLogORM`), `:78` (`AuditLogRow`),
`backend/app/routers/citizen.py:236-238`, `reporting.py:202`

**What is wrong.** `audit_logs` holds the hash-chained trail. `audit_logs_orm` is a
second, plain table with `client_ip` hardcoded to `"0.0.0.0"` in both writers.
`get_audit_trail` merges evidence, `audit_logs_orm` and `audit_logs` into one
sorted list with different field shapes (`sha256` meaning three different things).

**Why it matters.** There is no single authoritative custody record. Entries in
`audit_logs_orm` can be edited or deleted with no detection, and merging them with
chained entries lends them credibility they do not have. A court exhibit that lists
the uploader's IP as `0.0.0.0` is worse than no IP at all.

**Fix.** Delete `audit_logs_orm` and write evidence uploads into the chained table
only, with the real `request.client.host` (taken after trusted-proxy handling).

### F-13 — Timestamps are strings in three different formats
`backend/app/store.py:203` (`datetime.utcnow()` + `"Z"`),
`backend/app/routers/citizen.py:233` (`datetime.now().isoformat()`, naive local),
`backend/app/routers/reporting.py:206` (IST `isoformat()`),
`backend/alembic/versions/0001_initial_schema.py:44` (`sa.String()`)

**What is wrong.** All time columns are `String`. Three writers produce
`...Z`, a naive local time with no offset, and `+05:30`. `get_audit_trail` sorts
them with `entries.sort(key=lambda x: x.get("timestamp_ist", ""))`, i.e. a text
sort. `store.py:159` rebuilds the chain from
`order_by(AuditLogRow.timestamp_utc)`, also a text sort.

**Why it matters.** `"2026-03-15T05:00:00+05:30"` sorts before
`"2026-03-15T04:00:00Z"` even though it is later. After a restart the chain can be
rebuilt in the wrong order, so the next entry's `prev_hash` points at the wrong
predecessor and the chain forks permanently. Ordering evidence wrongly is a
defensible-process failure.

**Fix.** Use `TIMESTAMP WITH TIME ZONE` columns, always write
`datetime.now(timezone.utc)`, and order by `(timestamp_utc, id)` with a
monotonic sequence column as the tiebreaker.

### F-14 — Graph and risk endpoints are open to citizens, and disclose case ids
`backend/app/routers/forensics.py:37`, `:111`, `:84-109`

**What is wrong.** `/api/hops/{wallet_id}`, `/api/risk/{wallet_id}` and
`/api/dilution/calculate` depend on `get_current_user`, so a `Citizen` token passes.
`_risk_from_case` iterates **every** case and returns `case_id`, `label` and
`risk_score` for the matching wallet.

**Why it matters.** A victim account can walk wallet ids and learn the case numbers
and entity labels of unrelated investigations — including other victims' cases.
`/api/hops` also returns the hardcoded `FALLBACK` graph for any id, so the response
cannot be distinguished from real data.

**Fix.** Use `require_staff` on all three. Scope `_risk_from_case` to a `case_id`
path parameter and check the caller's access to that case.

### F-15 — Evidence content is thrown away after hashing
`backend/app/routers/citizen.py:228-239`

**What is wrong.** The file bytes are read into `content`, hashed, and then dropped.
`EvidenceFile` stores `filename`, `file_type`, `client_sha256`, `server_sha256` and
who/when. The bytes are never written to disk or object storage.

**Why it matters.** The system stores a proof of what it received but not what it
received. Nobody can later re-hash the object to show the exhibit has not changed,
and the dossier has to admit that the objects are not attached. Section 63(4)
requires the electronic record itself, not a receipt for it.

**Fix.** Persist the bytes (object storage or a content-addressed blob keyed by
`sha256`), record size and storage key, and add a verify endpoint that re-reads the
blob and compares the digest.

### F-16 — Unknown VASP label is silently attributed to CoinDCX
`backend/app/vasp_intel.py:20-25`

```python
for v in VASP_DIRECTORY:
    if v["platform"].lower() in lowered:
        return v
return VASP_DIRECTORY[0]   # CoinDCX
```

**What is wrong.** Any `VASPExchange` node whose label does not match a known
platform gets CoinDCX's record: `fiu_registered: true`, `re_id: VA000412`,
`lea_email: lea-compliance@coindcx.com`, `freeze_sla: < 4 hrs`.

**Why it matters.** A node named "Unknown Exchange" is reported as an FIU-IND
registered entity with a real registration number and a real compliance email, and
that metadata flows into the graph and the dossier. This is false attribution to a
named regulated company in a legal document.

**Fix.** Return `None` and mark the node `fiu_status: "unknown"` when no platform
matches. Never default to a real vendor.

### F-17 — No tests exist
Repository root; `backend/requirements.txt:17` lists `pytest==8.3.2`

**What is wrong.** `find` over the whole repo returns zero `test_*.py`,
`*_test.py`, `conftest.py` or frontend test files. `pytest` is installed but unused.

**Why it matters.** Every finding above is unguarded. The areas with the highest
legal risk — the audit chain, evidence hashing, the dossier generator and the
role checks — have no regression protection at all, so any future change to them is
unverified.

**Fix.** Add a minimal `backend/tests/` with: chain append + verify, evidence hash
mismatch rejection, role matrix per route, citizen isolation on `/citizen/cases`,
and a Sec 63 smoke test that asserts the PDF hash is in the ledger.

---

## Medium

### F-18 — Login throttle can be bypassed by spoofing `X-Forwarded-For`
`backend/Dockerfile` CMD, `backend/app/routers/auth.py:26-29`

`_throttle_key` uses `request.client.host`. The container runs uvicorn with
`--proxy-headers --forwarded-allow-ips='*'`, so uvicorn accepts `X-Forwarded-For`
from **any** peer, including a direct client. Sending a new header value per
attempt defeats the 5-per-5-minutes limit. The same setting makes every logged
`client_ip` untrustworthy.

**Fix.** Run with the platform's real proxy CIDRs only, and rate-limit on the
account (email) as well as the IP, backed by Redis or a DB table.

### F-19 — Public case intake has no limits
`backend/app/routers/citizen.py:124-181`

`create_citizen_case` is unauthenticated by design, but it also accepts
`evidence_contents: List[str]` — arbitrary CSV blobs, each parsed with pandas — with
no count limit, no size limit on the JSON body, and no rate limit. Every call adds a
case to the in-process dict and to Postgres. Rows from citizen text are written as
`"evidence_type": "confirmed"`.

**Fix.** Cap `evidence_contents` count and total bytes, rate-limit by IP, and label
citizen-supplied rows `"unverified"` so they cannot be read as confirmed evidence.

### F-20 — Webhook ingestion has no bound
`backend/app/routers/ingest.py:88-122`

Each call may append two new nodes and one edge, with `src`/`tgt` of unbounded
length, and the whole case document is rewritten each time. A key holder can grow a
single case without limit, inflating `total_inr` and memory.

**Fix.** Cap nodes and edges per case, cap string lengths, and reject payloads above
a fixed size.

### F-21 — Unbounded base64 image decode
`backend/app/routers/cases.py:112-118`, `backend/app/routers/reporting.py:126-137`

`base64.b64decode(graph_png)` has no size limit and `ImageReader` hands the bytes to
Pillow, which is exposed to decompression bombs. Any staff token can send a small
payload that expands into gigabytes.

**Fix.** Reject images above a few MB, set `Image.MAX_IMAGE_PIXELS`, and decode into
a bounded buffer.

### F-22 — Response header injection through `case_id`
`backend/app/routers/cases.py:151`, `backend/app/routers/reporting.py:220`

`filename={case_id}_dossier.pdf` and `filename={req.case_id}_sec63_dossier.pdf` put
caller-controlled text into `Content-Disposition`. A percent-encoded CR/LF in the
path segment reaches the header.

**Fix.** Allow only `[A-Za-z0-9._-]` in the filename, and use
`filename*=UTF-8''<quoted>`.

### F-23 — Client controls the chat roles sent to the LLM
`backend/app/routers/citizen.py:34-39`

`req.history` is spliced straight into `messages` before the user turn, so a caller
can send `{"role": "system", ...}` and override the assistant instruction. `history`
and `message` have no length cap, and the endpoint is unauthenticated.

**Fix.** Accept only `role in {"user", "assistant"}`, cap the history to the last N
turns and a total character budget.

### F-24 — Ingest writes into a seeded case when `case_id` is omitted
`backend/app/routers/ingest.py:29`, `:44`, `:90`

`case_id: str = Form("CYB-2026-089")` and `payload.get("case_id", "CYB-2026-089")`.
A machine client that forgets the field silently mutates a real case, and it will
look like legitimate enrichment.

**Fix.** Make `case_id` required and return 422 when absent.

### F-25 — Migration has no referential integrity and no key index
`backend/alembic/versions/0001_initial_schema.py:20-115`

No foreign keys from `evidence_files`, `audit_logs`, `generated_reports` or `notes`
to `cases`. `api_keys.key` has no index and no unique constraint even though it is
the lookup column on every authenticated ingest. All temporal columns are `String`.
No `updated_at`. `downgrade()` drops tables in a fixed order that will fail once FKs
are added.

**Fix.** Add `ForeignKey("cases.case_id")`, `unique=True, index=True` on
`api_keys.key`, and move times to `TIMESTAMPTZ`.

### F-26 — Migrations and seeding run as an import side effect
`backend/app/store.py:9-10`, `backend/app/db.py:81,106`

`init_db()` and `seed_users()` are called at module import. Importing anything that
touches `store` requires a live Postgres, runs Alembic, and can seed demo users and
cases. There is no separate startup hook; `main.py` has an `on_event` for the Neo4j
seed only.

**Fix.** Move both calls into the FastAPI `lifespan` handler, and keep `store` free
of import-time work.

### F-27 — Shared credentials in defaults and published ports
`backend/app/config.py:60-64`, `backend/app/config.py:82-84`,
`docker-compose.yml:6,14,20`

`POSTGRES_PASSWORD` defaults to `qnetra_pg_secure_2026` and
`NEO4J_PASSWORD` to `qnetra_neo4j_secure_2026`, in code and in compose. Compose
publishes `5432`, `7474` and `7687` on all interfaces.

**Fix.** Require the passwords when `IS_PRODUCTION`, bind the data ports to
`127.0.0.1`, and drop the credential defaults.

### F-28 — `/health` leaks driver error text
`backend/app/routers/health.py:11-24`

`db_error = f"{type(exc).__name__}: {exc}"[:200]` is returned in the body, which is
unauthenticated. psycopg2 errors commonly include the host, port, database and user.

**Fix.** Log the detail, return `"database unavailable"` to the caller.

---

## Low

### F-29 — Unauthenticated on-chain enrichment
`backend/app/routers/onchain.py:6-16`

No `Depends`. It returns fixed simulated telemetry (`balance_usdt: 12345.67`,
`tx_count: 42`) for any address. An unauthenticated caller sees data that looks like
a real lookup.

**Fix.** Require staff, and set `"source": "unavailable"` so the response cannot be
mistaken for real telemetry.

### F-30 — Dead and duplicated authorization helpers
`backend/app/auth.py:48`, `:69`, `backend/app/routers/settings.py:9-17`

`require_role` and `require_admin` are never used. `settings._admin` re-implements
the admin role list, and `auth.ADMIN_ROLES` is a third copy of it. The lists already
differ (`"agency admin"` is in `ADMIN_ROLES` and in `settings`, `"superadmin"` is in
neither).

**Fix.** Keep one role constant, one `require_admin`, and delete the rest.

### F-31 — Mutable default arguments in Pydantic models
`backend/app/models.py:23`, `:36`

`metadata: Dict[str, Any] = {}` and `clusters: List[Dict[str, Any]] = []`. Pydantic
v2 copies these, so this is not a live bug today, but it becomes one if any model is
converted to a plain dataclass.

**Fix.** Use `Field(default_factory=dict)` / `Field(default_factory=list)`.

### F-32 — Full scans per request
`backend/app/routers/cases.py:59-69`, `backend/app/routers/dashboard.py:20-46`

`correlations` compares the node set of one case with every other case, and
`_triage_hours` loops every case against the whole `AUDIT_LOGS` list. Both are
O(cases × entries) per request, in memory.

**Fix.** Keep a node-id index and a per-case audit index; move the aggregation into
SQL.

### F-33 — Audit endpoints are unpaginated
`backend/app/routers/cases.py:26-53`

`/cases/{id}/audit` returns every log entry for the case, and `/audit-trail` merges
three sources into one list, with no limit. `AUDIT_LOGS` grows forever in memory.

**Fix.** Add `limit`/`offset` with a hard maximum.

### F-34 — A citizen cannot open their own case graph
`backend/app/routers/cases.py:17`

`get_graph` uses `require_staff`, so the complainant receives 403 for their own case
id. The citizen UI therefore depends on the demo fallback path.

**Fix.** Allow the case owner through, using the same owner check as
`upload_evidence`.

### F-35 — Duplicate API keys would raise 500
`backend/app/auth.py:83`

`.one_or_none()` raises `MultipleResultsFound` if two rows share a key. With no
unique constraint on `api_keys.key` that is possible.

**Fix.** Add the unique constraint, and use `.order_by(created_at.desc()).first()`.

### F-36 — Login throttle lives in one process
`backend/app/routers/auth.py:24-41`

`_FAILS` is a module dict. It resets on restart and does not apply across machines.

**Fix.** Move it to Postgres or Redis with a timestamp column.

### F-37 — No input bounds on identity fields
`backend/app/routers/auth.py:47-57`, `backend/app/routers/citizen.py:124`

`email` is a bare `str` with no `EmailStr` and no length cap; `password` has a
minimum of 8 but no maximum, so a 10 MB password runs PBKDF2 over 10 MB of input on
an unauthenticated endpoint. Free-text fields (`narrative`, `complainant_name`,
`utrs`) have no caps either.

**Fix.** Use `EmailStr`, `max_length` on every string field, and a password maximum.

---

## Notes on things that are done correctly

Recorded so the report is not read as uniformly negative:

- Neo4j queries are parameterised (`w=wallet_id`), so there is no Cypher injection.
- The traversal is bounded (`*1..3` plus `LIMIT 500`) and has a 3 s connection
  timeout with a fallback.
- Passwords use PBKDF2-SHA256 at 200k iterations and `hmac.compare_digest`, with a
  constant-time legacy path.
- `verify_password` never logs or returns which part failed, and login returns a
  single "Invalid credentials" for both unknown user and wrong password.
- The evidence upload rejects a client/server SHA-256 mismatch and records the
  rejection.
- CORS is an explicit origin list with `allow_credentials=False`.
- `.env` is git-ignored and not tracked (`git ls-files` shows only `.env.example`).
- The production guard in `config.py` refuses to boot on the default JWT secret.

## What I could not check

1. **Runtime behaviour.** No Docker, no migrations and no server were started, per
   the read-only rule, and there is no test suite to run. Every finding is static.
   The concurrency findings (F-01, F-02) are certain from the code but were not
   reproduced under load.
2. **The live Fly deployment.** `HANDOFF.md` says the backend is not deployed yet and
   `fly.toml` says secrets come from `fly secrets set`, so I cannot see whether
   `JWT_SECRET_KEY`, `DATABASE_URL` and `CORS_ORIGINS` are set on the app. F-05
therefore breaks the local quickstart and anyone who reuses the example file, not
a production machine I could inspect.
