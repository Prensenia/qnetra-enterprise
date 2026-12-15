# 8. Product — what the officer and citizen see

## 97. What should an officer see first?
- **Problem:** The dashboard opens on a risk score and a graph; the officer needs the next legal step.
- **Why India:** The first decision is usually "which bank/exchange do I write to now, and what is the legal basis?" A score without an action wastes the golden hour.
- **Answer:** Show case id, incident time, amount in scope, evidence status, and the next step (preserve/serve s.94, apply under s.107), then the graph and score with reasons.
- **Code:** Dashboard card and investigate page order: case header, actions, graph, reasons, dilution, audit.
- **Status:** partial

## 98. What should a citizen see?
- **Problem:** The victim sees police jargon and a graph.
- **Why India:** The victim needs 1930, the bank fraud desk number, the case id, what to do next, and what happens to their data, in simple words and their language.
- **Answer:** Show a receipt with case id, file hash, next steps, 1930 link, bank desk, and a plain statement that recovery is not guaranteed.
- **Code:** Helpdesk + case-submitted pages use plain labels, the golden-hour banner, and translations; no graph on the citizen side.
- **Status:** partial

## 99. Which languages are supported?
- **Problem:** The officer/UI is English-only; the victim speaks Hindi or Punjabi.
- **Why India:** Indian cyber victims are not all English-literate; a translated notice must not mistranslate a legal term.
- **Answer:** Ship reviewed translations for the citizen flow (English, Hindi, Punjabi, Tamil, Telugu, Bengali) and a glossary for legal terms; do not machine-translate a court document without review.
- **Code:** `frontend/lib/translations.js` holds the strings; the citizen helpdesk and receipt read the selected language; the PDF stays in English with a reviewer note.
- **Status:** partial

## 100. Is it accessible?
- **Problem:** Small grey text, mouse-only graph, no labels for screen readers.
- **Why India:** Accessibility is an Assistive Technology requirement and a legal expectation under the RPwD Act 2016; older officers and Divyangjan users need it.
- **Answer:** Body text at least 12px, keyboard reachable controls, visible focus, alt/aria labels, text alternative to the graph, high-contrast mode, reduced motion.
- **Code:** `a11y.js`, `Narrator.jsx`, `A+` mode, node `<select>` list; UI check keeps body copy ≥12px.
- **Status:** partial

## 101. Does it work on a slow or no connection?
- **Problem:** The station has 2G/3G or the connection drops mid-form.
- **Why India:** District networks are unreliable; a victim may lose network mid-upload.
- **Answer:** Small payloads, no heavy assets, hash before upload, retry with a clear state, local parsing; never fake a response when the API is down.
- **Code:** API timeout 10s/30s, retry button, local Q-Sahayak engine, no client-side demo substitute on a 4xx/5xx error.
- **Status:** partial (drafts kept on device; correlation has pending and retry; no offline queue)

## 102. Does it work on a phone?
- **Problem:** The victim only has a phone; the officer may be on a tablet.
- **Why India:** Most citizens file from a phone; a horizontal-scrolling page loses complaints.
- **Answer:** Single-column at 360px, stacked panels, large tap targets, no fixed-width tables; graph gets a real minimum height.
- **Code:** Tailwind responsive classes in helpdesk and investigate; UI check screenshots at phone width.
- **Status:** partial (panels stack and wrap at 360px; not device-tested)

## 103. Is every action audited?
- **Problem:** An export or setting change leaves no trace.
- **Why India:** Audit trail is part of the case record and DPDP accountability; the court and the defence will ask who did what.
- **Answer:** Log create, read of sensitive data, ingest, upload, export, settings/key changes, correlation runs, and login with actor, role, IP and UTC time.
- **Code:** `add_audit` and `append_audit_row`; correlation/settings routes append rows; the audit chain is append-only.
- **Status:** partial

## 104. Does the UI ever show a made-up number?
- **Problem:** A missing score renders as 0; a missing feed renders a demo balance.
- **Why India:** A false number in a court document or officer decision is worse than "unknown"; the earlier demo data fallback was a critical audit finding.
- **Answer:** Show `UNSCORED` or "unavailable" with the reason; no fallback data on an API error; demo mode only when explicitly enabled.
- **Code:** `UNSCORED` in `onchain.py`; error state in `api.js`; report prints UNSCORED instead of 0.
- **Status:** solved

## 105. Does every analytic screen say what it does not prove?
- **Problem:** A correlation or risk score is read as a finding.
- **Why India:** The mandatory disclaimer covers guilt; an analytic result also needs specific limits (time/amount matching cannot prove identity; taint is a policy model; heuristics have false positives).
- **Answer:** Put a short "What this does not prove" list under the result: correlation, risk score, taint/dilution.
- **Code:** Correlation response includes `does_not_prove`; the UI shows it; risk/dilution cards carry the same explanation.
- **Status:** partial (correlation and taint screens show limits; some charts still silent)

## 106. Do the demo logins keep working?
- **Problem:** A UI overhaul breaks the seeded demo accounts or leaves a default password in production.
- **Why India:** The pilot/jury demo depends on `admin@cybernautics.in`, `auditor@cybernautics.in`, `victim.demo@citizen.in`; a default credential in production is a serious vulnerability.
- **Answer:** Seed demo accounts only in development/test or when `SEED_DEMO_USERS=true`; keep the login flow and per-tab session; production takes its own password.
- **Code:** `db.py: seed_users` guard; `conftest.py` sets test passwords; login page and `session.js` unchanged by the overhaul.
- **Status:** solved

## 107. Are error messages actionable?
- **Problem:** The screen shows a raw stack trace or "Something went wrong".
- **Why India:** A clerk or officer needs to know whether to retry, call the nodal officer, or fix the file.
- **Answer:** Plain message + next step + retry; server errors logged with a short id; no raw exception to the client.
- **Code:** `ErrorBanner.jsx`, route error handlers return fixed detail text, `/health` hides the driver exception.
- **Status:** partial

## 108. Can an expert reproduce the output?
- **Problem:** Nobody can explain where a score or match came from.
- **Why India:** An expert deposition and a defence cross-examination will ask for inputs, formula, version and repeatability.
- **Answer:** Show inputs, weights, formula, tool version and timestamps; the same inputs give the same result (deterministic); record the version in the audit row.
- **Code:** Pure functions in `correlate.py`/`onchain.py`; weights in one place; output carries `engine_version`.
- **Status:** partial (correlation returns engine version and reasons; other screens partial)

## 109. Are keys kept out of the browser and repo?
- **Problem:** A chain API key is placed in `NEXT_PUBLIC_*` or committed in a test.
- **Why India:** A leaked key exposes victim-linked queries and breaks the DPDP security duty; the repo is shared and audited.
- **Answer:** Enter keys through an admin-only server route; store encrypted; return only a mask/fingerprint; never put a key in client code, tests, docs or git.
- **Code:** BYOK routes and `credentials.py`; `.env` ignored; gitleaks in CI; chain keys follow the same rule (Wave C).
- **Status:** solved

## 110. Where does the legal disclaimer go?
- **Problem:** The disclaimer is hidden in a footer or omitted from an export.
- **Why India:** Every officer output must carry: "This is an analytical lead, not a final finding of guilt. Output generated requires independent verification under Section 94 BNSS 2023." A court exhibit without it presents a machine opinion as a finding.
- **Answer:** Put it in the API response, on every officer screen, in the PDF, and in the correlation result; never hide it behind a tooltip.
- **Code:** `DISCLAIMER` constant in `reporting.py`; repeated in UI cards and in the correlation response.
- **Status:** solved
