# Q-Netra — fresh-perspective review after Wave 4

Read-only review of the working tree on `main` after Wave 4, with the local API running (`http://127.0.0.1:8000`) and the frontend on `http://127.0.0.1:3100`. I did not use the earlier reports as evidence. Every claim has a file and line, or a request I sent. Where I could not verify something, I say so.

Method: read `backend/app/{access,auth,audit,db,onchain,credentials}.py` and the routers; filed complaints through the public route; tried the attacks from the previous review again with the seeded accounts and two fresh accounts; ran the suite, the linter and the build. No database row was edited by hand except the one deliberate tamper described in §2, which was restored.

---

## 1. What changed, and whether it holds

**Complaint ownership (`backend/app/access.py`).** Intake now writes the desk into the case: `owner_agency: DEFAULT_INTAKE_UNIT` (`routers/citizen.py:360`), and the default is configurable (`config.py`, `DEFAULT_INTAKE_UNIT`). `assert_case_access` refuses staff of another unit whenever a case carries an owner (`access.py:39-43`). A live test: an auditor of `FIU-IND Sandbox` asked for a complaint filed one second earlier → `403 Case belongs to another unit`; the officer of `Cyber Cell Chandigarh` got `200` and `owner_agency: "Cyber Cell Chandigarh"`. This closes the hole the last review reproduced.

**Service keys (`access.py:39-43`, `auth.py:79-86`, `routers/settings.py`).** The early `return case` for the `Service` role is gone. A machine key carries the unit that issued it (`api_keys.agency`, migration `0007`) and is checked by the same rule. A key issued with no unit is refused on every owned case, which is the safe direction. I did not issue a live key and drive an ingest with it; that path is covered only by the code and the suite.

**Email ownership (`access.py:33`, `routers/auth.py`).** A citizen whose address matches the complainant is refused unless the account is verified. Registration sets no verification and has no sender, so a self-registered account has no complaint access at all. Reproduction: filed a complaint, registered the complainant's exact address, got a token, then `/api/v1/citizen/cases/{id}` → `403 Verify this email address, or open the case with its receipt token`, and the queue → `200 []`. The takeover is closed, and it fails closed. The cost is that a self-registered citizen cannot read their own complaint by email; the receipt token is the path (`citizen.py:439-444`, `citizen.py:499`). Live: a fresh filing, read with its own `receipt_token` → `200`; with another case's token → refused; with no token → `401`.

**Upload token burn (`routers/citizen.py:578-590`).** The check and the burn are inside the case lock, so one token cannot be spent twice. Live race: two uploads with one token sent together → statuses `[200, 403]`, and the database held exactly one evidence row for that case.

**Audit chain (`app/audit.py:89`, `app/routers/reporting.py:128`, `app/routers/cases.py:75`).** The verifier now recomputes `audit_hmac` with `AUDIT_HMAC_KEY`, the same keyed value the writer stores (`db.py` `append_audit_row`). It is called by the audit-trail route and by the Section 63 export; the export returns `409` when any keyed row fails. A keyed row edited in the table (my test changes `details` in `audit_logs`) makes the export return `409 Audit chain does not verify at row …`; restoring the row makes the same export `200`. The old plain-SHA-256 comparison is gone.

**Two defects the fix exposed.** The stored ledger is not a single line. Ordering by `(timestamp_utc, id)` broke the chain at row 636 because 7 rows share a `prev_hash` with another row — the chain forked while writes were concurrent. Order now comes from the links themselves (`audit.py:67`), not the clock. Second, 839 rows were written before the key existed and can never be key-verified; guessing at verification would have let a rewritten row pass as "old". Migration `0008` records the scheme per row from the stored value, and the verifier counts those rows instead of pretending (`audit.py:107-113`). Live result: `chain_verified: true, chain_legacy_rows: 839`, and the PDF prints the split (`reporting.py:251`). **This is a real limitation**: the 839 pre-key rows, including the forks among them, are checked by link only, and no code change can repair that without rewriting audit history.

**Taint math (`app/onchain.py:102-113`).** An asset received at a node with no outgoing edge of that asset is now held there instead of being dropped when another asset forwards. `INR 100 + USDT 50` into one node with a `USDT`-only edge returns `{'INR': 100.0, 'USDT': 50.0}`, tested in `tests/test_taint.py`. Conservation now matches the docstring.

**Section 63 risk line (`routers/reporting.py:99-110`).** A node with no computed score prints `UNSCORED (no tracer score recorded for this node)`. A PDF for a case with an unscored wallet contains `UNSCORED` and does not contain `0/100 (LOW)` (test in `tests/test_sec63_route.py`).

**Citizen queue (`routers/citizen.py:460-482`).** Sorted newest first by `created_at` then case id, sliced by `limit`/`offset` before any case document is built. Live: `limit=2&offset=0` returned the two newest ids in order. Complaints past 200 are now reachable.

**BYOK (`routers/byok.py:146-150`).** With no `CREDENTIAL_ENCRYPTION_KEY`, saving a key returns `503 CREDENTIAL_ENCRYPTION_KEY not configured`. Live: `503`. Before, this was an unhandled `500`.

**Next.js (`frontend/package.json:17,33`).** `next` and `eslint-config-next` are `15.5.29`. `npm run typecheck`, `npm run lint` and `npm run build` pass; the App Router build renders all pages. `npm audit --omit=dev` reports `found 0 vulnerabilities` (it was 1 critical on 14.2.35). The app has no `next/image`, `rewrites` or `middleware`, so the advisories that needed those surfaces never applied. One worker is now explicit: `WEB_CONCURRENCY = "1"` in `backend/fly.toml` and the `Dockerfile` `CMD` passes `--workers ${WEB_CONCURRENCY:-1}`.

---

## 2. Attack attempts, after the fixes

**A. Read another unit's complaint.** Newly filed complaint, auditor token of another unit → `403`. Owner's officer → `200`. Blocked.
**A2. Take over a complainant's mailbox.** Register the address, read the case → `403`; list → `[]`. Blocked.
**A3. Guess another case's receipt token.** Random token → `401`. No token → `401`. Blocked.
**B. Upload bytes that differ from the hash.** Wrong digest → `400 TAMPER_DETECTED`; correct → `200` with the server digest; replay → `403`. Blocked.
**B2. Race one upload token.** Two concurrent uploads → one `200`, one `403`, one evidence row. Blocked.
**C. Certify a tampered ledger.** Direct `UPDATE audit_logs SET details = …` on a case's row → export `409`; restore → `200`. Note the limit: a *pre-key* row edited this way would not be detected, and the PDF says so.
**D. Reach officer data with a citizen token.** `/cases/{id}/audit` and `/audit-trail` with the citizen JWT → `403`; dashboard → `403`.
**E. Cross-unit metadata through correlations.** `/cases/{id}/correlations` now skips cases the caller cannot open, so a happy-path caller no longer learns another unit's case ids.
**F. Get a stored provider key out.** No route returns `encrypted_key`; the list carries mask and fingerprint only. Saving is now a clean `503` when the cipher key is unset.

---

## 3. What is still open

1. **A citizen cannot download their own exhibit.** `download_evidence` is `require_staff` (`routers/cases.py:141`) and the live citizen request is still refused. The receipt proves the digest; the victim cannot fetch the file. Functional gap, not a leak.
2. **Self-registered citizens have no route to `email_verified`.** There is no sender, so the flag is only set by an operator. The receipt token is the working path; a citizen account is not. This should be a product decision before an account-based flow ships.
3. **Pre-key audit rows.** 839 rows are outside the keyed chain, and 7 of them share a `prev_hash` with another row. They are counted and named on the certificate, not repaired — repairing means rewriting audit history, which the rules forbid.
4. **Case reads come from process memory** (`store.py:13`). One worker is now written into the deploy config, which is the correct pilot posture; a second machine would still serve stale cases and fork the chain.
5. **One provider key serves every unit.** `enabled_provider_key` (`credentials.py:55-69`) selects any enabled row, so unit A's saved key pays for unit B's requests. Cross-account use, not extraction.
6. **The certificate still takes two names and a graph image from the caller** (`routers/reporting.py:33-37`, graph block). The hash table is server-built; the signatories are typed text and the PDF says no DSC is embedded.
7. **Overseer findings I believe are wrong:** `backend/app/store.py:563` "staff accounts are seeded on every boot" (guarded in `db.py:156-164`), `backend/app/models.py:136` "hash column is nullable" (that is `GeneratedReport.pdf_sha256`; both evidence digests are `NOT NULL`, and `0005` tightened the schema), `frontend/lib/api.js:5` "hardcoded local API host" (development-only default), and `frontend/app/citizen/helpdesk/page.jsx:310` "success message after a caught failure" (the code warns when every upload failed). I sharpened one real blind spot in the reviewer itself: its scope-guard list did not contain `assert_case_access`, the name `citizen.py` imports, so a guarded route was reported as a blocker.

---

## 4. Verdict

**Yes for the pilot's scope — one unit, one machine, live complaints — with the limits above written down.** The two reasons the last review said no are gone and I reproduced both fixes against the running API: a complaint now belongs to a desk from the moment it is filed, and an email address is no longer a key to someone else's complaint. The audit chain now verifies the way it is written, the export refuses a tampered keyed row, the taint total conserves a mixed-asset flow, and the framework advisory is cleared.

I would not read this as "safe at any scale". The memory cache makes a second instance unsafe, 839 pre-key rows are outside the keyed check, and a victim still cannot download their own upload. Those are the next three things, in that order.
