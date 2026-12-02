# Blueprint: stackoverflow

match: Stack Overflow developer knowledge sharing

## Shared context

A Stack Overflow-like Q&A site with accounts, questions, answers, comments, votes, tags, search, custom filters, profiles and badges.

### Clock

The server uses a fixed clock: `now()` returns `process.env.ARC_NOW ?? "2026-07-21T12:02:00.000Z"`. All created/modified timestamps use `now()`. The browser clock is frozen by the tests at the same instant.

### Data model (`backend/src/schema.sql`)

- `User(id PK, email UNIQUE, name, password_hash, base_reputation DEFAULT 1, full_name, location, title, about, website, x, github, created_at)` — text columns default ''.
- `Session(token PK, user_id → User CASCADE)`
- `Tag(name PK, description, question_count INTEGER, related TEXT)` — related is a comma-separated tag list.
- `Question(id PK, title, body, author_id, base_score DEFAULT 0, views DEFAULT 0, asked_at, modified_at, edited 0/1, deleted 0/1)`
- `QuestionTag(question_id → Question CASCADE, tag → Tag, position, PK(question_id, tag))`
- `Answer(id PK, question_id → Question CASCADE, author_id, body, base_score DEFAULT 0, created_at, modified_at, edited 0/1, accepted 0/1, deleted 0/1)`
- `Revision(id PK, post_type 'question'|'answer', post_id, title DEFAULT '', body, tags DEFAULT '', summary, author_id, created_at)`
- `Vote(user_id, post_type, post_id, value ±1, created_at, PK(user_id, post_type, post_id))`
- `Comment(id PK, post_type, post_id, parent_id → Comment CASCADE nullable, author_id, body, created_at, edited 0/1, base_votes DEFAULT 0)`
- `CommentVote(user_id, comment_id → Comment CASCADE, PK(user_id, comment_id))`
- `RepEvent(id PK, user_id, delta, reason, question_id, vote_key nullable, seeded 0/1, created_at)`
- `Watch(user_id, tag, PK)`, `Filter(id PK, user_id, title, unanswered 0/1, sort, tags)`
- `Badge(name PK, tier 'Gold'|'Silver'|'Bronze', description, earn_count)`, `UserBadge(user_id, badge, notified 0/1, awarded_at, PK(user_id, badge))`

Derived values:
- reputation(user) = `base_reputation + SUM(delta of RepEvent rows with seeded = 0)`.
- score(post) = `base_score + SUM(Vote.value for that post)`.
- comment votes = `base_votes + COUNT(CommentVote)`.

### Seed (exact values; all accounts use password `Password123!`, created_at `2026-01-15T09:00:00.000Z`)

Accounts, email `<key>@example.com`, display name `Stack User` for all except `helpful_user` whose name is `Helpful User`. base_reputation: helpful_user 1250, activity_user 216, others 101. Keys in this order:
`stack_user, helpful_user, activity_user, profile_editor, question_creator, question_editor, question_deleter, question_upvoter, question_downvoter, answer_submitter, answer_voter, answer_accept_owner, answer_edit_user, answer_validation_user, answer_delete_user, question_comment_user, comment_edit_user, comment_delete_user, comment_vote_user, answer_comment_user, comment_reply_user, tag_watcher, filter_user, badge_user`.
profile_editor profile: full_name `Existing User`, location `Beijing`, title `Developer`, about `Existing biography`, website `https://example.org`, x `https://x.com/example`, github `https://github.com/existing`.

Tags `[name, question_count, related]`, description `<name> programming questions`:
python 20 "django,pandas,flask"; javascript 15 "react,node.js,typescript"; node.js 10 "http,retry,javascript"; http 8 "node.js,retry,rest"; retry 5 "http,node.js,resilience"; react 4 "javascript,state"; django 3 "python"; pandas 3 "python"; flask 2 "python"; typescript 2 "javascript"; rest 1 "http"; resilience 1 "retry"; state 1 "react".

`BODY` = `I am building a Node.js service and need a safe retry pattern for idempotent HTTP requests. I have already tried a simple timeout wrapper, but I need guidance on exponential backoff, duplicate suppression, timeout handling, and observability across intermittent failures in production. What patterns should I use and how should I structure retries so the client remains correct, debuggable, and safe for repeated delivery attempts?`
Default timestamp `H = 2026-07-15T12:00:00.000Z`. Every seeded question/answer also gets an initial Revision ("Initial revision").

Questions (title, author, tags, base_score, views, asked_at, modified_at; body BODY unless given):
1. `How can I safely retry an idempotent HTTP request in Node.js?` helpful_user [node.js,http,retry] 7→ see vote below, 42, 2026-07-01T08:00Z, 2026-07-10T09:30Z; answer by helpful_user `Use exponential backoff together with an idempotency key so duplicate requests can be safely retried without creating duplicate side effects in downstream services.` score 4 at 2026-07-02T10:00Z. activity_user has an upvote Vote(+1) on this question at 2026-07-11T09:00Z, so store base_score 6 (displayed score 7).
2. `SO Upvote Question` helpful_user [http] 7, 18, H, H. Must have NO comments.
3. `SO Downvote Question` helpful_user [http] 3, 9.
4. `SO Answer Sorting Question` helpful_user [retry] 2, 25; answers: helpful_user `Highest score answer: use bounded retries.` score 9 at 2026-07-05T12:00Z; stack_user `Recent answer: log each retry attempt.` score 2 at 2026-07-12T12:00Z.
5. `SO Expanded Comment Question` helpful_user [retry] 1, 14; seven question comments `Retry discussion comment 1..7` at `2026-07-15T12:0{i}:00.000Z`, authors alternate helpful_user (odd) / stack_user (even).
6. `SO Comment Edit Question` helpful_user [http] views 6; one comment by comment_edit_user `Can you share what you tried so far?` at `2026-07-21T12:00:00.000Z`.
7. `SO Comment Vote Question` helpful_user [http] views 6; one comment by helpful_user `Can you share what you tried so far?` at H with base_votes 1.
8. `SO Python Unanswered Recent` helpful_user [python] views 12, asked 2026-07-20T10:00Z.
9. `SO Python Answered Active` helpful_user [python] score 2, views 30, asked 2026-07-10T10:00Z, modified 2026-07-21T11:00Z; answer by helpful_user `Use a virtual environment per project and pin dependencies.` score 1 at 2026-07-21T11:00Z.
10. `How does React state update?` helpful_user [react,javascript] 5, 120, asked 2026-07-03T09:00Z, modified 2026-07-08T09:00Z, body `When I call setState several times in one event handler, React state does not update the way I expect. How does React batch and apply state updates, and how should I read the latest value?`; accepted answer by activity_user `Batch state updates safely. Use the functional updater form so each update reads the latest state.` score 6 at 2026-07-04T09:00Z; that answer has a comment by helpful_user `Check the state updater callback.` at 2026-07-04T10:00Z.
11. `SO Activity Owned Question` activity_user [javascript] score 3, views 11, asked 2026-07-06T09:00Z; answer by helpful_user `Profile the render path before optimizing.` score 1 at 2026-07-07T09:00Z.

RepEvent (seeded = 1, so they do not change reputation): activity_user +5 `question upvoted` question 11 at 2026-07-08T09:00Z; activity_user +10 `answer upvoted` question 10 at 2026-07-09T09:00Z.

Badges `[name, tier, description, earn_count]`: Great Answer Gold "Recognizes a great answer" 2; Famous Question Gold "Recognizes a famous question" 1; Good Answer Silver "Recognizes a good answer" 3; Good Question Silver "Recognizes a good question" 4; Teacher Bronze "Recognizes a helpful first answer" 5; Student Bronze "Recognizes a first well-received question" 7.
UserBadge: badge_user Teacher notified 0 (2026-07-20T09:00Z); helpful_user Teacher and Good Answer notified 1; activity_user Teacher notified 1.

### Business rules

- Votes on questions/answers toggle per user: clicking the same direction again removes the vote; the other direction replaces it. The author's RepEvent for that vote (`vote_key = "<userId>:<type>:<postId>"`) is replaced: up +10, down −2, reason `question upvoted` / `answer upvoted` / `question downvoted` / `answer downvoted`. Removing a vote deletes the event.
- Deleting an answer (owner only, not accepted) deletes RepEvents with vote_key ending `:answer:<id>`. Deleting a question (owner only) soft-deletes it, decrements its tags' counts and deletes its vote events.
- Accepting (question owner only) clears other accepted answers of that question, toggles this one.
- Comment edit: owner only and within 5 minutes of created_at by `now()`. Delete: owner only. Comment upvote toggles (no downvote).
- Question validation (create and update), in this order of reporting all that apply: title < 15 chars → `Title is required (minimum 15 characters)`; body < 220 chars → `Question body is required (minimum 220 characters)`; no tags → `Please add at least one tag`. Tags input is comma/space separated, lowercased, deduplicated; unknown tags are created with description `<tag> programming questions`. Creating adds +1 to each tag's question_count; editing moves counts.
- Answer body empty → `Body cannot be empty`. Saving an answer edit always adds a revision and sets edited = 1 even if the body is unchanged.
- Search: every whitespace-separated term must appear in title or body (case-insensitive); exact title matches first, then more title-term hits.
- Login validation: empty email → errors.email `Email cannot be empty`; malformed → `The email is not a valid email address`; empty password → errors.password `Password cannot be empty`; unknown → errors.email `No account found with this email`; wrong password → errors.form `The email or password does not match any account`. Response 422/401 `{ errors: { email?, password?, form? } }`.
- Sign up: duplicate → errors.email `Email is already in use`; password < 8 → errors.password `Passwords must contain at least 8 characters, including at least 1 letter and 1 number.`; success creates user with name = email, logs in (cookie), 201.
- Profile update (owner only): fields name, fullName, location, title, about, website, x, github; URL fields without scheme get `https://` prepended.
- Pending voucher style limits do not apply here.

### API contract

- `GET/POST/DELETE /api/session` (POST `{ email, password }`), `POST /api/users` sign up.
- `GET /api/questions?order=newest|active|score&tags=a,b&unanswered=1&page=1` → `{ questions: Summary[], hasNext }` (newest = asked_at DESC, active = modified_at DESC; 100 per page). `Summary = { id, title, askedAt, modifiedAt, views, score, answers, tags, author }`.
- `GET /api/search?q=` → `{ results: Summary[] }` (max 50).
- `POST /api/questions` `{ title, body, tags }` → 201 `{ question: { id } }` or 422 `{ errors: { title?, body?, tags? } }`.
- `GET /api/questions/:id?record=1` (record increments views) → `{ question: { id, title, body, askedAt, modifiedAt, views, edited, tags, score, vote, author, mine, comments, answers } }`; `author = { id, name, reputation, badges (count), createdAt }`; `answers[] = { id, body, createdAt, modifiedAt, edited, accepted, score, vote, author, mine, comments }`; `comments[] = { id, body, createdAt, edited, votes, author (name), mine, editable, voted, replies: Comment[] }` in created order (top level = parent_id null).
- `PUT /api/questions/:id` `{ title, body, tags, summary }`; `DELETE /api/questions/:id`; `GET /api/revisions/:type/:id` → `{ revisions }` newest first with `{ id, title, body, tags, summary, createdAt, author }`.
- `POST /api/questions/:id/answers` `{ body }`; `PUT /api/answers/:id` `{ body, summary }`; `DELETE /api/answers/:id`; `POST /api/answers/:id/accept`.
- `POST /api/votes/:type/:id` `{ direction: "up"|"down" }`; `POST /api/comments/:id/vote`.
- `POST /api/comments` `{ postType, postId, body }` or `{ parentId, body }` (reply); `PUT /api/comments/:id` `{ body }`; `DELETE /api/comments/:id`.
- `GET /api/tags` → `{ tags: { name, description, count, related }[] }` by count DESC then name; `GET /api/tags/:name` → `{ tag: {..., related: string[], watched } }`; `PUT /api/tags/:name/watch` `{ watch }`; `GET /api/tag-suggestions?q=` → `{ suggestions }` (tags starting with the last term; for an exact match also its related tags; max 6).
- `GET /api/sidebar` → `{ watched: string[], filters: {id,title,unanswered,sort,tags}[] }` for the session user (empty when logged out); `POST /api/filters` `{ title, unanswered, sort, tags }`.
- `GET /api/users` → `{ users: { id, name, email, location, reputation }[] }`; `GET /api/users/:id` → `{ profile: { id, name, email, fullName, location, title, about, website, x, github, createdAt, owner, reputation, badges: {name,tier}[], notification: badge name of the newest unnotified UserBadge (owner only) or null, answers: {id, body, accepted, score, questionId, questionTitle}[], questions: {id,title,views,score,answers}[], history: RepEvent rows newest first with questionTitle, responses: comments by others on the user's posts {id, body, author, questionId, questionTitle}, votes: owner only list {type, value, questionId, questionTitle} else null } }`; `PUT /api/users/:id`; `GET /api/badges`.

### Accessibility contract (exact)

Global layout:
- `<header>` (banner) with: text `Stack Overflow` (may be visually hidden), button `Products`, a `<form role="search">` containing `<input type="search" aria-label="Search">`; when logged out links `Log in` (`/login`) and `Sign up` (`/signup`); when logged in a link whose text is exactly the user's name (→ `/users/:id`) and a `Log out` button. Typing ≥1 char shows region `Search suggestions` (links to the top 5 matches by title) under the box; pressing Enter submits → `/search/<encodeURIComponent(q)>`.
- `<nav aria-label="Main navigation">` with buttons `Home`, `Questions`, `Tags`, `Users`, `Badges`; the current one has `aria-current="page"`. They navigate to `/`, `/questions`, `/tags`, `/users`, `/badges` and clear any applied custom filter.
- Right sidebar on `/`, `/questions`, `/search/:q`, `/tags/:name`: regions `The Overflow Blog` (≥1 external `<a href>` link), `Watched tags` (links per watched tag → `/tags/:tag`, or a text when empty), `Saved filters` (one button per saved filter, named by its title; or a text), `Hot Network Questions` (≥1 external link).

Question feed (on `/`, `/questions`, `/tags/:name`): `<section role="region" aria-label="Question feed">` containing an h1, button `Ask Question`, toggle buttons `Newest` and `Active` with `aria-pressed`, (on `/questions` only) button `Filter`, the summaries, and button `Next page` (disabled when no next page). Each summary is `<section role="region" aria-label={"Question " + title}>` with `<span role="status" aria-label="Score">n</span> votes`, `<span role="status" aria-label="Answer count">n</span> answers`, `<span role="status" aria-label="View count">n</span> views`, a link with exactly the title (→ `/questions/:id`), and one link per tag (text = tag → `/tags/:tag`). Default order newest.

Filter panel (on `/questions`, shown above the feed when toggled): region `Filter panel` with checkbox `Unanswered`, `<label>`ed select `Sort` (options Newest/Active/Highest score with values newest/active/score), `<label>`ed input `Tags`, buttons `Apply filter` and `Save custom filter`. `Save custom filter` opens `role="dialog" aria-label="Save custom filter"` (inline) with `<label>`ed input `Filter title` and buttons `Save filter` / `Cancel`. Save filter → POST, apply the criteria to the feed, close the dialog AND the panel (the next `Filter` click must open it again), reload sidebar. Clicking a saved filter in `Saved filters` → navigate `/questions` with that filter applied (store applied criteria in app-level state so the questions page reads them) and the panel, when reopened, shows those criteria (checkbox checked, sort selected, tags value).

Pages:
| Route | Content |
| --- | --- |
| `/` | Feed titled "Top Questions" + sidebar. |
| `/questions` | Feed titled "All Questions" with Filter + sidebar. |
| `/questions/ask` | h1 "Ask a public question"; question form (prefix ask) ; button `Post Your Question` → create → `/questions/:id`; errors shown under their fields. Requires login (redirect `/login`). |
| `/questions/:id` | Detail (below). |
| `/questions/:id/edit` | h1 "Edit question"; `<label>` select `Rev` listing revisions; question form prefilled; `<label>`ed input `Edit Summary`; buttons `Save edits` (→ detail) and `Cancel` (→ detail); region `How to Edit` with guidance list. |
| `/search/:q` | h1 "Search Results"; region `Search results` with summaries. |
| `/tags` | Region `Tags` containing h1, one `<section role="region" aria-label={"Tag " + name}>` per tag (in API order) with a link named the tag (→ `/tags/:name`), the description text, `<span role="status" aria-label="Question count">n</span> questions`; and a disabled button `Next page` inside region `Tags`. |
| `/tags/:name` | Region named `<Capitalized name> tag` (e.g. `Python tag`) with h1 `Questions tagged [python]`, the description, and when logged in a button `Watch tag` / `Unwatch tag`; region `Related tags` with tag links; then the feed filtered to that tag; sidebar. |
| `/users` | Region `Users`: per user a link whose accessible name is `"<name> <email>"` (aria-label) showing the name and email. |
| `/users/:id` | Profile (below). |
| `/users/:id/edit` | h1 `Edit your profile`; `<label>`ed inputs `Display name, Full name, Location, Title, About me (textarea), Website, X, GitHub` prefilled; buttons `Save and copy changes to all public communities` (PUT → back to profile with a `role="status"` message `Your profile was saved successfully.`) and `Cancel`. |
| `/badges` | Region `Badge catalog` with regions `Gold`, `Silver`, `Bronze`, each listing name, description and `<span role="status" aria-label={"Earn count " + name}>n</span>`. |
| `/login` | Region `Log in` containing a form: `<label>` `Email` input, link-style button `Forgot password?`, `<label>` `Password` input whose type toggles via button `Show password` / `Hide password`, submit button `Log in`, field errors as text under fields, form error under the password; below the form (inside the region) a link `Sign up` (→ `/signup`). Success → `/`. |
| `/signup` | Region `Sign up` with h1 `Join Stack Overflow`, `<label>` Email and Password inputs, help text "Passwords must contain a minimum of 8 characters.", submit button `Sign up`, consent text "By clicking “Sign up”, you agree to our terms of service and acknowledge you have read our privacy policy.", link `Log in` (→ `/login`). Success → `/`. |

Question detail (`/questions/:id`): load with `?record=1`.
- h1 title; button `Ask Question`.
- Meta line: `Asked <span role="status" aria-label="Asked">{date}</span>`, `Modified <span role="status" aria-label="Modified">{date}</span>`, `Viewed <span role="status" aria-label="View count">n</span> times`. Dates formatted `Jul 1, 2026 at 08:00` (UTC). No other element's text may start with "Asked" (author card uses lowercase "asked").
- `<section role="region" aria-label="Question post">`: vote column (button `Up vote` aria-pressed, `<span role="status" aria-label="Score">`, button `Down vote` aria-pressed), buttons `Save` and `Timeline`; body rendered as Markdown (paragraphs, **bold**, *italic*, `code`); tag links; buttons `Share`, `Edit` (→ edit page), `Follow`, and `Delete` (only when mine) ; "edited {date}" when edited; author card `<section role="region" aria-label="Author">` with "asked {date}", an `<img alt="{name} avatar">`, author name link, `<span role="status" aria-label="Reputation">n</span> reputation · {badges} badges`; then the question's Comments block.
- Timeline: clicking `Timeline` (question or answer) shows region `Revision history` with each revision's summary, author, date, title, body and tags; button `Close`.
- `<section role="region" aria-label="Answers">`: heading `<span role="status" aria-label="Answer count">n</span> Answers`, `<label>`ed select `Sorted by` (aria-label) with options exactly `Highest score`, `Trending`, `Date modified` (default Date modified = modifiedAt DESC; Highest score = score DESC; Trending = score DESC then modified). Each answer is `<section role="region" aria-label={"Answer by " + author.name}>` with its own vote column, accept control, body, buttons `Share`, `Edit` (mine), `Delete` (mine and not accepted), `Timeline`, "edited" marker, its Author region and its Comments block. Accept control: when accepted a button `Accepted answer` (disabled unless question is mine); when not accepted and the question is mine a button `Accept answer`; otherwise nothing. Answer edit happens inline: `<label>` `Body` textarea, `<label>` `Edit Summary` input, error text, buttons `Save edits` and `Cancel`.
- Below: `<label>` `Your Answer` textarea and button `Post Your Answer` (logged out → `/login`).
- Delete question/answer opens `role="dialog" aria-label="Confirm deletion"` explaining the deletion with buttons `Cancel` and `Confirm deletion`. Question deletion → navigate `/`.
- Comments block per post: `<section role="region" aria-label="Comments">` listing top-level comments; show only the first 5 until button `Show N more comments` is clicked. Each comment is `<section role="region" aria-label={"Comment " + body}>` containing: button `Up vote` (aria-pressed = voted), `<span role="status" aria-label="Comment votes">`, the body, author name, date, "(edited)" when edited, and actions `Reply`, `Edit` (only when editable), `Delete` (only when mine). Editing replaces the text with a `<form>` containing `<input aria-label="Comment">` prefilled; Enter submits. Replies: `<section role="region" aria-label="Replies">` (shown when replies exist or the reply box is open) listing `@{parent author} {reply body} – {reply author}`; the reply box has `<input aria-label="Reply">` and button `Add Reply`. Replies are not regions. At the end: button `Add a comment` which turns into a `<form>` with `<input aria-label="Comment">`; Enter submits.
- Comments/votes/accept require login; when logged out these actions navigate to `/login`.

Profile (`/users/:id`):
- Avatar, `<section role="region" aria-label="Public profile">` with h1 name, title, location, "Member since …", about.
- Button `Edit profile` when owner. Status message after save.
- `<nav aria-label="Profile navigation">` with buttons `Profile`, `Activity`, `Reputation` (Reputation selects the Reputation tab; the others select Summary).
- `<nav aria-label="Activity navigation">` buttons `Summary, Answers, Questions, Tags, Articles, Badges, Following, Bounties, Reputation, All actions, Responses, Votes` with `aria-current="page"` on the selected; `Votes` is disabled unless owner.
- `<section role="region" aria-label="Activity content">` showing the tab:
  - Summary: `Reputation <span role="status" aria-label="Reputation">n</span>` (the only Reputation status on the page), `role="status" aria-label="badge notification"` text "You earned the {badge} badge. Congratulations on the award!" when notification, region `Badges` (badge names), region `Recent activity` (asked/answered links).
  - Answers: buttons `Score`, `Activity`, `Newest`; list of answers with a link to the question title (→ `/questions/:id`), the answer body, score and a plain text badge `Accepted answer` when accepted; disabled button `Next page`.
  - Questions: rows with `<span role="status" aria-label="Score">`, `Answer count`, `View count` and the title link.
  - Reputation: region `Reputation history`: entries `+10` / `-2`, reason, question title link, date (newest first).
  - Responses: body – author, question link. Votes: "upvote on question" + question link.
  - Others: "Nothing to show in {tab} yet."

## File: backend/src/schema.sql
Depends on: -
Covers: all

All tables of the data model.

## File: backend/src/auth.ts
Depends on: backend/src/schema.sql
Covers: REQ-2

`import type Database from "better-sqlite3"` (`db: Database.Database`); `COOKIE = "so_session"`, `hashPassword`, `verifyPassword`, `sessionToken(req)`, `currentUser(db, req)` → `{ id, name, email } | undefined`, `startSession(db, res, userId)` (Max-Age=2592000), `now()` as in the clock section.

## File: backend/src/seed.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: all

`export function seed(db: Database.Database)` — insert everything listed in the Seed section exactly (skip when any User exists), in one transaction, using small helper functions `question(...)`, `answer(...)`, `comment(...)` that also insert the initial Revision rows.

## File: backend/src/common.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: all

Helpers shared by route files (`db: Database.Database`): `text(v)`, `reputation(db, userId)`, `score(db, type, id)`, `tagsOf(db, questionId)`, `badgesOf(db, userId)`, `author(db, userId)` → `{ id, name, createdAt, reputation, badges: count }`, `parseTags(v)`, `summary(db, row)` → Summary.

## File: backend/src/routes-questions.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts, backend/src/common.ts
Covers: REQ-1, REQ-3, REQ-4, REQ-6.3, REQ-6.4, REQ-6.5

`export function registerQuestionRoutes(app: Express, db: Database.Database)`: question list, search, create, detail (with answers and comments shaped as in the contract; `editable` = mine and `now() − created_at < 5 min`), update, delete, revisions, answers create/update/delete/accept, votes on posts — all business rules above.

## File: backend/src/routes-community.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts, backend/src/common.ts
Covers: REQ-2, REQ-5, REQ-6, REQ-7

`export function registerCommunityRoutes(app: Express, db: Database.Database)`: session (login/logout/current), sign up, comments create/update/delete/vote, tags list/get/watch/suggestions, sidebar, filters, users list/get/update, badges.

## File: backend/src/routes.ts
Depends on: backend/src/routes-questions.ts, backend/src/routes-community.ts
Covers: all

`import type { Express } from "express"; import type Database from "better-sqlite3"; export function registerRoutes(app: Express, db: Database.Database) { registerQuestionRoutes(app, db); registerCommunityRoutes(app, db); }`

## File: frontend/src/api.ts
Depends on: -
Covers: all

Types (`Summary, QuestionDetail, Answer, Comment, Author, Tag, Profile, Badge, SidebarData, Filter`) and wrappers over `http.ts` for every endpoint (returning `Promise<Result<T>>`), plus `formatDate(iso)` → `Jul 1, 2026 at 08:00` (UTC, months Jan..Dec) and `Markdown({ source })` is NOT here (see components).

## File: frontend/src/app-state.tsx
Depends on: frontend/src/api.ts
Covers: REQ-2, REQ-6

Export `AppProvider` and `useAppState()`. React context: `user`, `refreshUser()`, `setUser`, `sidebar` + `refreshSidebar()`, `appliedFilter: { unanswered, sort, tags } | null` + `setAppliedFilter`, `notice: string` + `setNotice` (a message shown on the next page, cleared when another page mounts after being shown once). Provider loads session and sidebar on mount and whenever the user changes.

## File: frontend/src/components.tsx
Depends on: frontend/src/api.ts, frontend/src/app-state.tsx
Covers: all

```
export function Markdown({ source })      // paragraphs split on blank lines; **bold**, *italic*, `code`
export function Layout({ current, sidebar, children })   // banner header + Main navigation + main + optional Sidebar (contract)
export function Sidebar()                 // four regions; saved filter buttons set appliedFilter and navigate("/questions")
export function SummaryRow({ question })  // region "Question <title>" (contract)
export function Feed({ heading, tag?, withFilter })   // region "Question feed": loads /api/questions with order, tag, and (withFilter) appliedFilter; Newest/Active buttons; Filter panel + Save custom filter dialog; Next page
```

## File: frontend/src/pages/QuestionPage.tsx
Depends on: frontend/src/api.ts, frontend/src/app-state.tsx, frontend/src/components.tsx
Covers: REQ-1.3, REQ-3.2, REQ-3.4, REQ-3.5, REQ-3.6, REQ-3.7, REQ-3.9, REQ-3.10, REQ-4, REQ-5

`export function QuestionPage({ id })` — the detail page per contract, including `<section role="region" aria-label="Question post">` (vote column, `<button type="button">Save</button>`, `<button type="button">Timeline</button>`, Markdown body, tag links, action buttons `Share`, `Edit`, `Follow`, `Delete`, author card, Comments block), answers with sort select, inline answer editing, timeline (`Revision history` region), confirm-deletion dialog, Your Answer. Reload the question after every mutation (without record=1). Do NOT wrap in `<Layout>` (`App.tsx` wraps all routes in `<Layout>`).

## File: frontend/src/pages/QuestionForms.tsx
Depends on: frontend/src/api.ts, frontend/src/app-state.tsx, frontend/src/components.tsx
Covers: REQ-3.3, REQ-3.4, REQ-3.8, REQ-3.9

```
QuestionFields({ value, errors, onChange, suggestions }) — <label> "Title" input; below it `<span role="status" aria-label="Title character count">{title.length}</span> characters`;
  buttons Bold / Italic / Code; <label> "Body" textarea; region "Preview" rendering <Markdown source={body}>;
  <label> "Tags" input; when suggestions non-empty: region "Suggestions" listing each suggestion as plain text (span); errors under their fields.
  Typing in Tags fetches /api/tag-suggestions?q=<value>.
export function AskPage()          // requires login; do NOT wrap in <Layout>
export function EditQuestionPage({ id })   // loads question + revisions first, then renders fields prefilled (tags joined by ","); do NOT wrap in <Layout>
```

## File: frontend/src/pages/Lists.tsx
Depends on: frontend/src/api.ts, frontend/src/app-state.tsx, frontend/src/components.tsx
Covers: REQ-1, REQ-6, REQ-7.3

`HomePage, QuestionsPage, SearchPage({ q }), TagsPage, TagPage({ name }), UsersPage, BadgesPage` per contract. Do NOT wrap any of these pages in `<Layout>` (`App.tsx` wraps every route in `<Layout>`).

## File: frontend/src/pages/Account.tsx
Depends on: frontend/src/api.ts, frontend/src/app-state.tsx, frontend/src/components.tsx
Covers: REQ-2

`LoginPage, SignupPage` per contract (forms use `noValidate`; field errors from the `errors` object). Success: `refreshUser()` then `navigate("/")`. Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Profile.tsx
Depends on: frontend/src/api.ts, frontend/src/app-state.tsx, frontend/src/components.tsx
Covers: REQ-2.3, REQ-2.4, REQ-7

`ProfilePage({ id })` and `ProfileEditPage({ id })` per contract. Profile tab state is local (default Summary, reset on mount). Do NOT wrap in `<Layout>`.

## File: frontend/src/App.tsx
Depends on: frontend/src/app-state.tsx, frontend/src/components.tsx, frontend/src/pages/QuestionPage.tsx, frontend/src/pages/QuestionForms.tsx, frontend/src/pages/Lists.tsx, frontend/src/pages/Account.tsx, frontend/src/pages/Profile.tsx
Covers: all

`export function App()` — provider + route switch in this order: `/questions/ask`, `/questions/:id/edit`, `/questions/:id`, `/questions`, `/search/:q`, `/tags/:name`, `/tags`, `/users/:id/edit`, `/users/:id`, `/users`, `/badges`, `/login`, `/signup`, `/`. Key each page by the path. Layout `current` = home|questions|tags|users|badges per route (question/ask/search/tag pages → questions; profile pages → users).
