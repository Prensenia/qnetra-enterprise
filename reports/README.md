# Q-Netra reports

- Date: 2026-12-12
- Commit: `be2d55c`
- **No product code was changed.** Every file here is a copy of a report that already lives in
  `docs/` or `overseer/reports/`. Read this folder, not the originals, unless you are editing.

Read in this order. This file is `README.md`; it is the index only, not a report.

## 1. The merged report — start here

| File | Size | What it is |
|---|---|---|
| `audit-major/AUDIT_MAJOR.md` | 32.9 KB | All nine expert audits plus the senior review merged into one: scorecard, 31 de-duplicated blockers by theme, a four-phase fix plan, and 17 decisions. |
| `audit-major/AUDIT_MAJOR.pdf` | 465.8 KB | The same report as a printable PDF, 15 pages. |
| `audit-major/AUDIT_SENIOR_REVIEW.md` | 47.5 KB | The cross-cutting senior review: what it would not ship, and why the earlier overseer scores were too high. |
| `audit-major/AUDIT_SENIOR_REVIEW.pdf` | 764.3 KB | The senior review as a PDF, 19 pages. |

| `ENGINEERING_REPORT.md` | — | The pass in one document: waves, commits, proofs, false positives, open findings and the rerun commands. |

## 2. The machine check

| File | Size | What it is |
|---|---|---|
| `overseer/OVERSEER_LATEST.md` | 18.6 KB | The newest read-only overseer run: real check output and one score per profession. Score 4.7/10, verdict STOP. |
| `overseer/oversee-20261212-1709.md` | 18.6 KB | The same run kept under its own timestamp, so a later run does not overwrite the evidence. |

## 3. The nine expert audits

| File | Size | What it is |
|---|---|---|
| `experts/01-design.md` | 43.9 KB | Design and UX: layout, type, colour, components, states, language. Overall 4/10. |
| `experts/02-security-ops.md` | 29.9 KB | Security and ops: identity, authz, crypto, abuse, recovery. |
| `experts/03-crypto-forensics.md` | 28.0 KB | Evidence, crypto-forensics and Section 63: hash integrity, custody, certificate. Overall 2.5/10. |
| `experts/04-foundation.md` | 31.7 KB | Foundation: single process, split transactions, failure handling, test health. |
| `experts/05-accessibility.md` | 31.0 KB | Accessibility against WCAG 2.2 AA: keyboard, screen reader, contrast, forms, language. |
| `experts/06-fullstack-api.md` | 33.9 KB | The browser-to-server contract: chain anchor, error shape, dead routes, duplicate logic. |
| `experts/07-database-devops.md` | 31.0 KB | Postgres, Alembic, backup, Fly, Docker: schema, transactions, query health, restore. |
| `experts/08-product-legal.md` | 29.7 KB | Police workflow and legal fit: lifecycle, roles, DPDP, CERT-In, BSA. Overall 3/10. |
| `experts/09-forensic-tooling.md` | 36.4 KB | An examiner's view: acquisition, integrity, analysis, the tools to integrate, court fit. Overall 2/10. |

## 4. Printable PDFs of the experts

| File | Size |
|---|---|
| `pdf/01-design.pdf` | 792.0 KB |
| `pdf/02-security-ops.pdf` | 546.2 KB |
| `pdf/03-crypto-forensics.pdf` | 422.9 KB |
| `pdf/04-foundation.pdf` | 627.7 KB |
| `pdf/05-accessibility.pdf` | 570.5 KB |
| `pdf/06-fullstack-api.pdf` | 782.1 KB |
| `pdf/07-database-devops.pdf` | 626.6 KB |
| `pdf/08-product-legal.pdf` | 455.9 KB |
| `pdf/09-forensic-tooling.pdf` | 533.1 KB |
| `pdf/AUDIT_MAJOR.pdf` | 465.8 KB |
| `pdf/AUDIT_SENIOR_REVIEW.pdf` | 764.3 KB |

## 5. Not here yet

| File | What it is |
|---|---|
| `live/LIVE_PENDING.md` | Says what the live browser audit will contain and where it will land. Until that report exists, every browser result is UNVERIFIED. |

## Where these came from

- The merged report and the experts: `docs/AUDIT_MAJOR.md`, `docs/AUDIT_SENIOR_REVIEW.md`,
  `docs/audit-experts/`.
- The PDFs: `docs/pdf/`.
- The overseer run: `overseer/reports/`.

This folder is ignored by git, so a generated report here is not part of a commit. Two files are tracked on purpose with `git add -f`: `reports/live/LIVE_AUDIT.md` and `reports/ENGINEERING_REPORT.md`.
