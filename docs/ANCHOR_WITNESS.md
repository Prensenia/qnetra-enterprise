# Anchor witness — publishing the audit chain outside the database

Status: implemented by `scripts/anchor_witness.py`, tested by
`backend/tests/test_anchor_witness.py`. Round 7 fix for the audit finding that
the chain anchor lives in the same Postgres as the evidence.

## Why this exists

Every audit row, every chain anchor and every evidence blob live in one
Postgres database. The in-app tamper check (`GET /api/v1/audit/verify`) reads
the audit rows and the anchor table from that same database, so anyone who can
write to the database can rewrite a row, its digest and its anchor together and
the check still says OK. The fix is an external anchor witness: a value
computed from the chain, published somewhere the database writer cannot reach,
so a later comparison can prove the chain was not rewritten after publication.

## What gets published

One JSON **witness record** per UTC day. It covers every row of the
`chain_anchors` table whose `timestamp_utc` falls on that day — the anchors are
the chain's spine (each one pins a row's HMAC and the HMAC before it), so
hashing them pins every link of the chain for that day without dragging in the
free-text `details` field.

The record contains:

| field | meaning |
|---|---|
| `schema` | `qnetra-anchor-witness-v1` |
| `date_utc` | the UTC day the record covers, `YYYY-MM-DD` |
| `start_sequence` | the lowest anchor sequence of that day (`null` on an empty day) |
| `end_sequence` | the highest anchor sequence of that day (`null` on an empty day) |
| `count` | how many anchors that day carries |
| `merkle_root` | the Merkle root over the day's anchors (below) |
| `leaves` | one `{sequence, digest}` pair per anchor, in sequence order |
| `record_sha256` | SHA-256 of the record without this field (below) |

The record carries no export timestamp and no machine name: the same chain
always exports to the same bytes.

## The exact bytes that are hashed

Any third party with read access to `chain_anchors` must be able to recompute
every value below from this section alone.

### One anchor's leaf

For each anchor of the day (a `chain_anchors` row, in `sequence` order), the
**leaf line** is the six stored fields joined with `|` (pipe, ASCII 0x7C), in
this order, with no padding, no quoting and no trailing newline:

```
sequence|case_id|previous_hmac|hmac|timestamp_utc|audit_id
```

Every value is used exactly as stored. `sequence` is the decimal integer with
no leading zeros. `timestamp_utc` is the stored string byte for byte — the app
writes `2026-12-25T10:11:12.123456Z`; the stored value, not a reformatted
date, is hashed. No anchor field contains `|` today; if one ever did, the line
would still be deterministic and recomputable, just not splittable.

The **leaf digest** is `SHA-256` of that line's UTF-8 bytes, as lowercase hex.

### The Merkle root

The day's leaf digests, in `sequence` order, form level 0 of the tree.

- While a level has more than one digest and its length is odd, its last digest
  is appended once (it is paired with itself).
- The next level is, for each pair `(left, right)`, the SHA-256 of
  `left_hex + right_hex` — the two 64-character lowercase hex strings
  concatenated as ASCII text, no separator, no decoding to raw bytes.
- When one digest remains, that is the day's `merkle_root`.

A day with exactly one anchor has that anchor's leaf digest as its root. A day
with **no anchors** has the root of no bytes at all:
`e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`.

### The record file and its digest

The exported file is UTF-8 JSON with two-space indent, LF line endings, keys in
the fixed order shown in the table above. `record_sha256` is SHA-256 of the
record **without** the `record_sha256` field itself, serialised as compact JSON:
keys sorted, `,` and `:` as separators, ASCII only, then UTF-8 bytes. This is an
integrity check, not a signature — anyone can recompute it — so the record's
authority comes from where it is kept, not from the digest.

### A worked example

Two made-up anchors for 2026-12-25, values shown so every number below can be
recomputed with any SHA-256 tool:

```
anchor 7: case_id CYB-2026-101, previous_hmac 64 zeros,
          hmac 55957b9cef0fbe6f507241508b1677d2bac690b80470a2568a555c6de39912ce,
          timestamp_utc 2026-12-25T09:00:00Z,
          audit_id 11111111-1111-1111-1111-111111111111
anchor 8: case_id *, previous_hmac <anchor 7's hmac>,
          hmac c3d3ea4a2005337a30867422d6792015d1ab0008e7f689de6956efe5573d7459,
          timestamp_utc 2026-12-25T10:11:12.123456Z,
          audit_id 22222222-2222-2222-2222-222222222222
```

- anchor 7's leaf line:
  `7|CYB-2026-101|0000…0000|55957b9c…12ce|2026-12-25T09:00:00Z|11111111-…-111111111111`
- anchor 7's leaf digest:
  `4141964fd45ce88132e6e2d32405b4ec6fa57857ed7867e38264da748b1b450b`
- anchor 8's leaf digest:
  `a5853dba4b12031a4ec37f277f69a7d817bec387d9fef172a5114f4f63360bc1`
- the pair text hashed for the root is those two hex strings concatenated:
  `4141964f…b1b450ba5853dba…360bc1` (128 ASCII characters)
- the root:
  `000014e56d82c8b86b535461880b73cb2cfba453fa3490180f278ed953ce282f`
- the full record's `record_sha256`:
  `6c86620a13cb7cab427d618f3a344bacfcaf751f1150f42ef401b8ef241d72c1`

## The day and its sequence range

`start_sequence` and `end_sequence` are the lowest and highest anchor sequence
numbers of that UTC day, and `count` is how many anchors that day carries.
Sequences are handed out in write order, so a day is normally one contiguous
run, but the record does not assume that: `leaves` lists the sequences that day
actually holds, and verification compares those sets, so a gap inside a range
is data, not an error.

An **empty day** (no audit writes that day, or the first export before any
write) exports `count` 0, `start_sequence` and `end_sequence` `null`, `leaves`
`[]` and the empty root above. That is a valid record and verifies PASS as long
as the database still has no anchors for that day.

## Running the tool

Run it with the repository Python environment (the backend venv); it needs the
Postgres driver `psycopg2` that `backend/requirements.txt` already ships. It
runs `SELECT`s only and never talks to any third-party service.

### export

```bash
.venv/bin/python scripts/anchor_witness.py export --date 2026-12-25 \
  --out /srv/qnetra-witness/anchor-2026-12-25.json
```

- `--date` is the UTC day, `YYYY-MM-DD`. A future date is refused: it has no
  anchors to pin.
- `--out` writes the record to a path; `--stdout` writes the same bytes to
  standard output instead (give exactly one of the two).
- `ANCHOR_SINK_TOKEN` must be set to a non-empty value. It authorises the
  export, is never printed, never written into the record, and has no default.
  When it is missing the export stops with one clear error line and exit code 2.

### verify

```bash
.venv/bin/python scripts/anchor_witness.py verify --record /srv/qnetra-witness/anchor-2026-12-25.json
```

`--date` is optional; when given it must agree with the record's day. Verify
recomputes the day from the current database and prints `PASS` or `FAIL` as the
first line. A FAIL names the cause — `changed anchor at sequence N` (with the
record's and the current leaf digest), `missing anchor at sequence N`, or
`extra anchor at sequence N` — then both roots. Missing rows means the database
no longer has an anchor the record published; changed hashes means a row was
rewritten (even consistently with its audit row — the published digest no
longer matches); extra rows means the database holds an anchor for that day the
record does not know.

### Exit codes

| code | meaning |
|---|---|
| 0 | export wrote the record, or verification PASSed |
| 1 | verification FAILed: the chain no longer matches the record (missing, changed or extra anchors), the record file was modified after export, or the record is internally inconsistent |
| 2 | usage or configuration error: bad arguments, malformed or future date, missing `ANCHOR_SINK_TOKEN`, unreachable database, or a record file that is not a well-formed witness record |

An unexpected internal error also exits 2: the tool prints one line with the
exception type instead of a traceback, so cron and Task Scheduler still see a
single clear line, and an exception can never produce a PASS or a FAIL verdict.

## The daily schedule an operator runs

Export each day shortly after it closes: **once a day, at/after 00:05 UTC,
export the previous UTC day**. Exporting the current, unfinished day is allowed
but produces a partial witness — any anchor written later that day makes verify
report it as an extra row.

The database connection comes from the environment, exactly like the backend:
`DATABASE_URL`, or the `POSTGRES_HOST` / `POSTGRES_PORT` / `POSTGRES_DB` /
`POSTGRES_USER` / `POSTGRES_PASSWORD` pieces. The token comes only from
`ANCHOR_SINK_TOKEN`. Keep both in a file readable only by the task account.

### cron (Linux)

On a box whose clock runs UTC:

```cron
# /etc/cron.d/qnetra-anchor-witness — 00:05 UTC every day
SHELL=/bin/sh
5 0 * * * qnetra cd /opt/qnetra && \
  set -a && . /opt/qnetra/secrets/anchor.env && set +a && \
  D="$(date -u -d 'yesterday' +%F)" && \
  .venv/bin/python scripts/anchor_witness.py export --date "$D" \
    --out "/srv/qnetra-witness/anchor-$D.json" >> /var/log/qnetra-anchor-witness.log 2>&1
```

`anchor.env` holds `DATABASE_URL` and `ANCHOR_SINK_TOKEN` with mode 600. If the
box runs IST instead of UTC, fire at 05:35 IST; cron wakes in local time, so
set the hour for your clock.

### Windows Task Scheduler

Task Scheduler fires in local time; on an IST box 05:40 IST is 00:10 UTC. The
action computes yesterday's UTC date itself:

```powershell
$d = (Get-Date).ToUniversalTime().Date.AddDays(-1).ToString('yyyy-MM-dd')
Set-Location 'C:\qnetra'
$env:ANCHOR_SINK_TOKEN = (Get-Content 'C:\qnetra\secrets\anchor_sink_token.txt' -Raw).Trim()
$env:DATABASE_URL      = (Get-Content 'C:\qnetra\secrets\anchor_database_url.txt' -Raw).Trim()
& .\.venv\Scripts\python.exe scripts\anchor_witness.py export --date $d `
  --out "C:\qnetra\witness\anchor-$d.json" *>> C:\qnetra\witness\anchor-witness.log
```

Register it (adjust the account):

```
schtasks /Create /TN "Q-Netra Anchor Witness" /SC DAILY /ST 05:40 /RU QNETRA\SvcAnchor
```

Never put the token itself in the task's command line: it is visible to anyone
who can read the task. Keep it in the ACL-restricted file shown above, and
restrict that file to the task account. The paths are examples; they are not
this repository's paths.

## How an operator or a court checks it later

1. Keep every exported record somewhere the database writer cannot reach (next
   section). The record is the evidence; the tool only computes it.
2. At any later time, run `verify` with that record against the database:
   `PASS` means the day's anchors in the current database still match the
   published record; `FAIL` names the first diverging sequence and digest and
   says whether rows are missing, changed or extra. Exit code 0/1 makes the
   result scriptable.
3. The record itself carries everything a reader needs: the day, the sequence
   range, the count, one leaf digest per anchor, the Merkle root and the
   record digest. A third party can check the record's own integrity without
   the database: recompute `record_sha256` per the rule above, and recompute
   the Merkle root from `leaves`. With database read access they can go
   further and rebuild every leaf line from `chain_anchors` per this document.

## Publishing the record off-box

The tool sends nothing anywhere; publication is the operator's manual step, and
its whole value lies in choosing storage the database writer cannot rewrite.
Any of these works, in increasing strength:

- copy the day's record (or just its `merkle_root` line) to a separate host the
  database operator does not administer;
- write it to offline media kept with the case file (CD-R/USB in the evidence
  safe, with the root noted in the case diary);
- email it to a second organisation (the bank's or FIU-IND's nodal desk) so an
  independent copy exists outside the police infrastructure.

Publish daily, and record in the case diary where each day's record is kept.

## What this proves — and what it does not

**Proved:** after a day's record is published off-box, any later change to that
day's anchors in the database — a rewritten anchor (even if the audit row is
rewritten to match, with or without the HMAC key), a deleted anchor, or an
inserted one — makes `verify` FAIL against the published record. Rewriting the
audit rows alone is already caught inside the app by the anchor check; the
witness closes the remaining hole, a consistent rewrite of rows and anchors
together.

**Not proved:**

- Tampering **before the first publication** of that day is undetectable by
  this witness: there is no earlier record to compare against. Days before the
  tool was first run are unwitnessed.
- An attacker who can also **rewrite the published record where it is kept**
  defeats it. That is why the record must live outside the database writer's
  reach, and why the record digest is an integrity check, not a signature.
- An attacker who holds the database, the `ANCHOR_SINK_TOKEN` **and** the
  record store could re-export a record for the rewritten chain and swap it in.
  The witness raises the bar from "one database write" to "three separate
  compromises"; it is not a cryptographic notary.
- The record says nothing about the *content* of cases or evidence; it pins the
  custody chain's hashes only.
