# Common rules (prepended to every task blueprint)

## Template files (already present, never rewrite)

- `backend/src/server.ts` opens SQLite (`DATABASE_URL` or `backend/data/app.db`), executes `backend/src/schema.sql`, calls `seed(db)` exported from `backend/src/seed.ts`, calls `registerRoutes(app, db)` exported from `backend/src/routes.ts`, adds `express.json()`, a JSON 404 for unknown `/api` routes, a JSON 500 handler, and serves the built frontend with an SPA fallback. Backend imports of local files end in `.js` (NodeNext), e.g. `import { seed } from "./seed.js"`.
- `frontend/src/router.tsx` exports `navigate(path, { replace? })`, `useLocation()` → `{ path, search, hash }` (re-renders on navigation and back/forward), `matchRoute(pattern, path)` → decoded params object or `null`, and `Link` (an `<a href>` that navigates in-app; `/api/...` hrefs and `download` links behave natively). Import `Link` from `./router` (or `../router` inside `pages/`) and pass `href` (required).
- `frontend/src/http.ts` exports `get, post, put, patch, del` → `Promise<{ ok, status, data, error }>`; `error` is the server's `{ error }` message. Cookies are sent automatically.
- `frontend/src/main.tsx` renders `<App />` exported (named export) from `frontend/src/App.tsx`. `frontend/src/style.css` imports Tailwind.

## Backend rules

- Express 5 + better-sqlite3 (synchronous API: `db.prepare(sql).get/all/run`, `db.transaction(fn)()`). Use double-quoted identifiers in SQL.
- Always type the database handle with `import type Database from "better-sqlite3"` (`db: Database.Database`), matching `server.ts`. Never define a custom `interface DB` that conflicts with `Database.Database`.
- Every error response is JSON `{ error: "<exact message>" }` with the status given in the blueprint; messages shown to users are tested verbatim.
- Read cookies from `req.headers.cookie` by splitting on `;` (no cookie-parser dependency). Set cookies with `res.setHeader("Set-Cookie", "...; Path=/; HttpOnly; SameSite=Lax")`.
- Passwords: `crypto.scryptSync(password, salt, 32)` with a random hex salt, stored as `salt:hash`; compare with `timingSafeEqual`.
- Seed functions are idempotent: return early when the first seeded row already exists.

## Frontend rules

- React 18 function components with hooks, Tailwind classes, TypeScript strict. No other libraries.
- `App.tsx` chooses the page from `useLocation().path` with `matchRoute`. The URL path is the page identity: every view a test reloads must have its own route.
- Single `<Layout>` ownership: when `App.tsx` wraps routes in `<Layout>`, page components (`pages/*.tsx`) must NEVER render `<Layout>` themselves (never duplicate headers or `<nav>` landmarks on a page).
- Each page loads its own data in `useEffect` keyed by its route params, and renders from React state.
- Forms prefilled from server data: render the form only after the data has loaded, and initialise its state once from that data; a late response must never overwrite what the user typed.
- After a navigation, never show data of a previous page: reset page state when params change (key the page component by its params in `App.tsx`).
- After every mutation, reload the affected data from the server.
- Accessible names and ARIA roles in the blueprint are tested verbatim with exact matching; there must be only one visible element with a given `(role, accessible name)` on the page unless scoped inside distinct named regions/items as specified. Use `aria-label` when visible text differs from the required name.
- Honour the exact element role in the blueprint: when the blueprint specifies **button** `X` (even when clicking navigates, e.g. `button Book (→ /booking/:id)` or `button Modify search (→ /)`), render `<button type="button" onClick={() => navigate(...)}>`, NEVER `<Link>`/`<a>`; when it specifies **link** `X`, render `<Link href="...">`; when it specifies **tabs**, render `role="tab"` with `aria-selected`.
- When a date or city picker dialog/popover is open, hide any underlying date strip (`Date bar` / `Travel dates`) as specified so duplicate date buttons do not coexist in the accessibility tree.
- `role="region"` elements always carry `aria-label`. A region that may be empty still renders a visible heading or message so it has size.
- Status/notice messages render in the normal page flow (never `position: fixed` over content).
- Buttons are `<button type="button">` unless they submit a `<form>`; links are `Link`/`<a href>`.
- A checkbox or radio is a native `<input>` with an associated `<label>` (or `aria-label`) giving its exact name; keep it controlled with state updated in `onChange`.
