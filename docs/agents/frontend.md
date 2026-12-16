# Frontend agent rules

Work only in `frontend/`. Read `AGENTS.md` and `docs/SPEC.md` first.

- Stack: Next.js App Router, React, Tailwind, Cytoscape.js. Files are `.js`/`.jsx`.
- Keep JSDoc types on props and helpers. Do not add `any`. Do not weaken `tsconfig.json`.
- The backend owns truth. Never invent a case id, hash or risk score in the browser.
- Use `frontend/lib/api.js` for every request. Do not add a second fetch base or a
  hardcoded host. `NEXT_PUBLIC_API_URL` must be set at build time.
- A network failure shows an error with a retry. There is no silent demo fallback.
- Every input needs an id and a label or `aria-label`. Every button needs text or
  an `aria-label`. Body text is at least 12 px.
- Citizen screens must work in the supported Indian languages. Officer output
  carries the analytical-lead disclaimer.
- Check before commit, from `frontend/`: `npm run typecheck`, `npm run lint`.
  Run `npm run build` before a deploy. There is no browser test runner, so say
  what you did not view in a browser.
