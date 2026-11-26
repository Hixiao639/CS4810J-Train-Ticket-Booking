# Blueprint: github

match: GitHub Collaboration Platform | github collaboration | pull request

## Shared context

A simplified GitHub ("Codehub"): accounts and sessions, organizations with people and teams, repositories with branches, files, history, forks, access grants, branch protection, issues and pull requests with reviews, checks and merging. Backend: Express 5 + better-sqlite3. Frontend: React 18 + Tailwind with the template router and `http.ts`.

### How the tests navigate (drives the page design)

The test helper `clickVisibleTarget(page, name)` looks, immediately after the previous action, for the FIRST visible `link` named `name`, then `button`, then any element whose exact text is `name`; if none exists yet it reloads the home page and tries there. Consequences:

1. The home page must link (by visible title) every seeded issue, pull request and the latest commits of the busiest repository, plus links `Issues`, `Pull requests` and `Compare` for it, every organization (by display name) and every readable repository (by repository name).
2. Navigation links of organization, team and repository pages (`Repositories`, `People`, `Teams`, `Members`, `Settings`, `Code`, `Issues`, `Pull requests`) must render from the URL before any data arrives, and the tabs of one organization / team / repository are one mounted component that keeps its loaded data while the next tab refreshes (App remount key: `org:{login}`, `team:{org}/{team}`, `repo:{owner}/{name}`; other pages key by path+search).
3. Exactly-matched names and texts must be unique on the page (Playwright strict mode). Visible captions that would collide (sidebar captions `Reviewers`, `Assignees`, `Labels`, `Milestone`; field captions next to selects/comboboxes) are rendered with CSS: `<span aria-hidden="true" className="pseudo-label" data-label="Reviewers" />` with `.pseudo-label::before { content: attr(data-label) }`, and the control carries `aria-label`. Native `<select>` options put their text in the `label` attribute with no child text (`<option value="main" label="main" />`), so options never count as page text.

### Seed data (backend/src/seed.ts; password of every account `Valid-password-123!`)

Accounts (email `{username}@example.test` except `alice-dev` → `alice.dev@example.test`): alice-dev, password-change-success, password-change-invalid, password-change-required, recovery-visibility, recovery-invalid-code, recovery-success, org-owner, new-member, existing-member, org-member, protected-member, team-maintainer, collaborator, repo-owner, repo-admin, visibility-admin, fork-user, branch-contributor, default-branch-admin, default-branch-viewer, file-contributor, issue-author, issue-commenter, issue-editor, issue-viewer, protection-admin, protection-viewer, pr-author, pr-contributor, pr-maintainer, pr-reviewer, pr-viewer, draft-author, bob-reviewer, acme-bot.

Organization `acme-demo` (display name `Acme Demo`): owner org-owner; members existing-member, org-member, protected-member, team-maintainer, bob-reviewer, repo-admin. Teams: `platform-team`, `frontend-team` (parent platform-team; team-maintainer is its maintainer), `frontend-child` (parent frontend-team), `access-role-team`.

Repositories (default branch `main`, all owned by acme-demo unless noted):
- `acme-docs` public, "Acme documentation and search helpers". History on main: "Initial import" by acme-bot 30 days ago (`LICENSE`, `src/index.ts`, `src/search.ts` v1); "Document search flow" by alice-dev 3 days ago (adds `src/README.md` with content `Document search flow\n`, changes `src/search.ts` to v2). Branch `feature-search` from main: "Sort matching items" by bob-reviewer (search.ts v3). Branch `draft-feature` from main: "Draft onboarding text" by draft-author (adds `docs/onboarding.md`). Branches `pr-branch-1` … `pr-branch-12` from main, each one commit "Update onboarding notes part N" by pr-author changing search.ts to v3. Protection rule `{ pattern: "main", approvals: 1, checks: ["test"] }`. No root README.
- `secret-research` private; `visibility-demo` public; `branch-switch-demo` public with branch `feature-search` that adds `main-only.md`; `default-branch-demo` public with branch `release` (adds `RELEASE.md`); `file-management-demo` public; `branch-protection-demo` public (no rules). Simple repos have `README.md` + `notes.txt` from one "Initial import" commit.
- `repo-owner/acme-docs` private (user repo); `fork-user/acme-docs-fork` private, forked from acme-demo/acme-docs.
- search.ts versions: v1 `items.filter(item => item.includes(query))`; v2 adds a trimmed lower-cased `needle`; v3 also sorts the result — write each as a 3–5 line TypeScript function `findItems(items, query)`; they never contain the words used by the tests (commit, changed, review, pending, test).
- Labels per repo `bug, documentation, enhancement`; milestones `v1.0, v2.0`.

Access grants (`Access(repo, subject_type user|team, subject, role)`): acme-docs: repo-admin admin, issue-editor triage, issue-viewer read, pr-contributor write, pr-maintainer maintain, pr-reviewer write, pr-author write, protection-admin admin, draft-author write, pr-viewer read, team frontend-team write, team access-role-team write. visibility-demo: visibility-admin admin, collaborator write. branch-switch-demo: branch-contributor write. default-branch-demo: default-branch-admin admin, default-branch-viewer read. file-management-demo: file-contributor write. branch-protection-demo: protection-admin admin, protection-viewer read.

Issues in acme-docs (numbers in this order, author alice-dev, state open unless noted; body in quotes): 1 `Improve onboarding` "Describe the onboarding improvement."; 2 `Legacy welcome text` closed; 3 `Closable onboarding issue`; 4 `Protected onboarding issue`; 5 `Commentable onboarding issue`; 6 `Comment validation issue`; 7 `Milestone onboarding issue`; 8 `Labelable onboarding issue`; 9 `Editable onboarding issue`; 10 `Original issue title`; 11 `Assignable onboarding issue`. Bodies never contain "comment", "closed", "open", "review", "required", "protection" or "pending".

Pull requests in acme-docs (base main, author pr-author, check `test: Success` by acme-bot, body "Updates the onboarding material."): `Improve onboarding` (pr-branch-1), `Overview onboarding PR` (2), `Public onboarding PR` (3), `Reviewable onboarding PR` (4), `Pending review onboarding PR` (5), `Reviewer request onboarding PR` (6), `Mergeable onboarding PR` (7, timeline has an approved review by bob-reviewer), `Blocked onboarding PR` (8), `Closable onboarding PR` (9), `Protected onboarding PR` (10, author alice-dev), `Change request onboarding PR` (11), `Protection status onboarding PR` (12, check `test: Pending`), `Draft onboarding update` (head draft-feature, draft, author draft-author).

### Permissions

Repository level for a viewer: public repo → read (1) for everyone; user-owned repo owner → admin (5); org owner → admin; max over direct user grants and grants of teams the user belongs to (`read 1, triage 2, write 3, maintain 4, admin 5`). Org members get nothing extra for private repos. Level 0 = invisible (404 "Repository not found").
- signed in + read: create issues, comment, fork, review (not own PR), add pending line comments.
- triage or the author: edit title/description, labels, milestone, assignees, close/reopen.
- write: create branches and files, create PRs, set check status, merge (when not blocked), request reviewers (also the PR author), close/reopen PRs (also the author), mark ready (also the author).
- admin: settings (visibility, access, default branch, protection rules).
Merge is blocked when a protection rule matches the base (exact or `prefix*`) and the PR has fewer approving reviews (latest review per non-author reviewer) than required, any required check is not `Success`, or a latest review requests changes.

### API (JSON; errors `{ error }`, registration errors `{ errors: string[] }`)

Sessions use an HttpOnly cookie `session` (random token in table Session).
- `GET /api/session` → `{ user | null }`; `POST /api/session {login, password}` (login = username or email, case-insensitive) → `{ user }` or 401 `Invalid credentials`; `DELETE /api/session`.
- `POST /api/users {username, email, password, confirm, agree}` → collect all errors: `Username format is invalid` (1–39 chars `[a-z0-9]` with single inner hyphens, no leading/trailing hyphen), else `Username already exists`; `Email format is invalid` (one @, ≤ 254, domain with a dot and non-empty labels), else `Email already exists`; `Password requirements are not satisfied` (12–128 chars, upper, lower, digit, symbol, no whitespace), else `Passwords do not match`; `Agree to terms is required`.
- `POST /api/password-reset {email}` → always `{ code: "123456" }`. `POST /api/password-reset/confirm {email, code, password, confirm}` → `Verification code is invalid` / password errors / ok (updates the matching account, if any, and ends its sessions).
- `PUT /api/me/password {current, password, confirm}` → `Current password is required` (empty current), `Current password is incorrect`, password errors, ok.
- `GET /api/users?q=` → `{ users: string[] }` (username contains q, max 20).
- `GET /api/home` → `{ orgs: [{login, displayName}], repos: RepoSummary[], featured }`; featured = the readable repo with most issues+PRs: `{ owner, name, base: defaultBranch, compareHead: first non-default branch not starting with "pr-branch" or "draft", items: [{number, title, kind}] ordered kind ASC ("issue" before "pull") then number, commits: last 5 of the default branch newest first [{sha, message}] }`.
- `GET /api/search?q=&repo=owner/name` → `{ repos, code: [{path, line}], scope }`; global: readable repos whose name, full name or description contains q (case-insensitive; empty q → none). Scoped: code results = files of the default branch whose content (first matching line returned) or path contains q.
- Orgs: `GET /api/me/orgs`; `POST /api/orgs {login, displayName}` (`Organization name format is invalid`, `Organization name already exists` also when a user has that name; blank display → login; creator becomes owner); `GET /api/orgs/:org` → `{ org, role, repos (readable), denied (names of org repos the viewer cannot read, only for members), members [{username, role}] (owners first), teams [{name}] (members only) }`; `POST /api/orgs/:org/members {login, role}` (owner only; `Account not found`, `Account is already a member`); `DELETE /api/orgs/:org/members/:username` (owner only; also removes team memberships).
- Teams: `POST /api/orgs/:org/teams {name}` (members; `Team name is invalid` using the username rule; creator becomes maintainer); `GET /api/orgs/:org/teams/:team` → `{ org, team {name, parent}, members, teams (other team names), canManage (org owner or team maintainer) }`; `POST …/members {username}`; `DELETE …/members/:username`; `PUT /api/orgs/:org/teams/:team {parent}` → walking up from the new parent reaching this team → `Cyclic team hierarchy is not allowed`.
- Repos: `POST /api/repos {owner, name, description, visibility, readme}` (`Repository name is required`, `Repository name is invalid`, `Repository name already exists on this account`; readme → main has `README.md` = `{name}\n` and one "Initial commit"); `GET /api/repos/:o/:r?branch=` → `{ repo: RepoSummary, level, defaultBranch, branch, branches, files (path → content of that branch), commitCount, protections, canAdmin, canWrite, signedIn }` with `RepoSummary = { owner, name, fullName, description, visibility, updatedAt, forkOf: "owner/name" | null }`; `GET …/commits?branch=` (newest first); `GET …/commit/:sha` → `{ commit, files: FileDiff[] }`; `POST …/branches {name, from}` (write; `Invalid branch name`, `Branch already exists`); `PUT …/default-branch {branch}` (admin); `PUT …/visibility {visibility}` (admin); `POST …/files {branch, path, content, message}` (write; `Invalid file path` for empty, leading/trailing `/`, `.`/`..` segments or `\:*?"<>|`; default message `Create {path}`); `POST …/forks {name, visibility}` (signed in; into the user's namespace; private source stays private; conflict `Repository name already exists on this account`; copies all branches and history, no protections); `GET/PUT …/access` (admin; PUT upserts `{type, subject, role}`); `POST …/protections {pattern, approvals, checks}` (admin; replaces a rule with the same pattern); `GET …/compare?base=&head=` → `{ branches, base, head, commits (head commits not on base), files: compare of the two trees, identical, canWrite }`.
- Issues/PRs: `GET …/issues?kind=issue|pull`; `POST …/issues {title, body}` (`Title is required`); `POST …/pulls {base, head, title, body, draft}` (write; `Title is required`; identical branches rejected); `GET …/issues/:n` → `{ number, kind, title, body, state (open|closed|merged), author, createdAt, labels, milestone, assignees, timeline, available {labels, milestones}, pull: null | { base, head, draft, reviewers, checks, pending (the viewer's own pending line comments), commits, files, blocked, canMerge }, viewer, canTriage, canWrite, canAdmin, isAuthor }`; `PATCH …/issues/:n` with any of `title` (`Title is required`), `body`, `state` (adds event `closed this issue|pull request` / `reopened this …`), `labels`, `milestone`, `assignees`, `reviewers` (unknown → `Account not found`), `draft: false` (event `marked this pull request as ready for review`); `POST …/comments {body}` (`Comment cannot be empty`); `POST …/pending {path, line, body}`; `POST …/reviews {state: approved|changes_requested|commented, body}` (authors may only comment; requesting changes needs a body; the viewer's pending comments are appended to the review body as `path:line text` lines and cleared); `PUT …/checks {name, status: Pending|Success|Failure}` (write; records `by`); `POST …/merge` (write, open, not draft, not blocked) → base files = head files, head-only commits appended to base, the PR stores its final diff and commits, state `merged`.
- Timeline items `{ id, type: comment|event|review, author, body, at, state? }`.
- Diff: `FileDiff = { path, additions, deletions, lines: [{ type: add|del|ctx, text, oldNo, newNo }] }` from an LCS line diff.

### Routes (frontend)

`/` home, `/login`, `/signup`, `/password_reset`, `/settings`, `/settings/security`, `/organizations`, `/organizations/new`, `/orgs/:org` (+ `/repositories`, `/people`, `/teams`), `/orgs/:org/teams/new`, `/orgs/:org/teams/:team` (+ `/members`, `/settings`), `/new`, `/search?q=&repo=&type=`, `/:owner/:repo` (`?branch=&path=dir`), `/:owner/:repo/blob?branch=&path=&q=`, `/commits?branch=`, `/commit/:sha`, `/new?branch=` (new file), `/fork`, `/settings` (+ `/access`, `/branches`), `/compare?base=&head=`, `/issues`, `/issues/new`, `/issues/:n`, `/pulls`, `/pull/:n` (+ `/commits`, `/files`). Owner links go to `/orgs/{owner}`.

### Page contract (exact names; regexes in parentheses are what the tests use)

Header (every page): link `Homepage` (aria-label; visible text "Codehub"), `<input type="search" aria-label="Search">` (Enter → `/search?q=…` plus `&repo=owner/name` when a repository page — or a scoped search page — is open; its value is reset to the URL's q on every navigation), link `Sign in` ALWAYS present (signed-in users may switch accounts), signed out: link `Sign up`; signed in: link `New repository` and button `Account menu` (aria-label) whose visible text is the username. The menu (rendered only while open; closes on navigation) has links `Your organizations` and `Settings` and button `Sign out`. Sign out opens `role="dialog" aria-label="Sign out"` with buttons `Confirm sign out` (DELETE session, clear the session, navigate "/") and `Cancel`.

Accounts: `/login` labels `Username or email`, `Password`, submit `Sign in`, links `Create an account`, `Forgot password`; error `Invalid credentials`; success → refresh session, navigate "/". `/signup` labels `Username`, `Email`, `Password`, `Confirm password`, checkbox `Agree to the terms` (unchecked), submit `Create account`, `noValidate`; errors as a list; on failure keep username/email and clear both passwords; success → `/login` with notice "Account created. Sign in to continue.". `/password_reset`: label `Email`, submit `Send reset link` → then text `Your verification code is 123456` and labels `Verification code`, `New password`, `Confirm password`, submit `Reset password` → `Password updated` or the error. `/settings` (profile) and `/settings/security` share a nav with links `Public profile` and `Password and authentication`; security page labels `Current password`, `New password`, `Confirm password`, submit `Update password`, messages exact. Labels are `<label>` elements wrapping their input.

Home: aside lists "Organizations" (links by display name) and "Repositories" (links by repo name, owner as separate text). Featured card: links `Issues`, `Pull requests`, `Compare` (`compare?base={base}&head={compareHead}`), every item as a link by title (prefixed by a small "Issue"/"PR" text), heading "Recent history" with links by commit message. No other links with those names.

Search page: nav links `Repositories` and (scoped only) `Code`; default type = code when scoped, else repositories. Repository results: link by repo name + full name text; none → `No results`. Code results: link by file name (last path segment) to the blob page with `&q=`, the path as text, and the matching line in a `<pre>` with the query wrapped in `<mark>`; none → `No code results`. Never show a repository tab bar here.

Organizations: `/organizations` heading `Your organizations`, link `New organization`, list of links by display name with `@login · role` as separate text. New org form: `Organization name`, `Display name`, submit `Create organization` → `/orgs/{login}`. Org page `<h1>`: display name + `<span>@login</span>`; nav links `Overview`, `Repositories`, `People`, `Teams` (always). Repositories tab: textbox `Find a repository` filtering by name as the user types, a visibility select `Type`; links by repo name; each denied repo as a non-link item `<span>{name}</span><span>Access denied</span>`. People: button `Add member` (owners) toggles a form that STAYS open after success: label `Username or email`, combobox `Role` (button-based, options `Member`, `Owner`, default member), submit `Add member`; success message `Added {login} to {display}`; member rows: username text once, role badge in lower case (`member`/`owner`), and for owners a button `Member menu {username}` opening `role="menu"` with menuitem `Remove from organization` → dialog `Remove member` with buttons `Remove` and `Cancel`. Teams tab: link `New team` (always) and links by team name. New team: `Team name`, submit `Create team` → team page.

Team page: `<h1>` team name; nav links `Members`, `Settings` (always). Members: button `Add member` (managers; hidden while the form is open), form with `<input type="text" aria-label="Username">`, submit `Add member`, `Cancel`; rows with username text and button `Remove {username}`. Settings (managers, else `Access denied`): native select `Parent team` (value = team name, `""` = "No parent team" option), button `Save`; the selected value is initialised from the server once and never overwritten by a refresh while it differs.

Repository shell (all repository pages): `<h1>` with links owner and repo name separated by ` / `; badge `Public` or `Private` (the only text on the page containing those words); `Forked from {owner/name}` (one `<p>` with a link) for forks; nav links `Code`, `Issues`, `Pull requests`, `Settings` (always; non-admins get `Access denied`). While loading, render the shell from the URL.

Code page: button `Branch {name}` (`/branch /i`) opening a popup with `<input aria-label="Find a branch">` (autofocus; Escape closes), `role="listbox"` of `role="option"` items named by branch (filtered as you type; picking navigates `?branch=`), writers also get option `Create branch {q} from {current}` for a new valid name; no match → `No matching branch`, invalid name (no match) → `Invalid branch name` instead. Then link `Commits` with the count outside the link; buttons `Fork` (signed in; → fork page), `Add file` (writers; menu with menuitem `Create new file`), `Code` (clone popover: tablist with tabs `HTTPS`, `SSH`, readonly input `Clone URL`, button `Copy clone URL` → clipboard + text `Copied`). Description text, breadcrumb for subdirectories, list of directory and file links by name, README preview (h2 file name, `<pre>` content). Empty → `This repository is empty.`. Blob page: breadcrumb whose last part is a link to the file itself, one `<div>` per line (line numbers aria-hidden), query highlighted with `<mark>` when `q` is present. Never show the latest commit message on code or blob pages.

History and diffs: commits page heading `History of {branch}`, rows with a link by message and `<span>{author}</span> · <span>{n days ago}</span>`. Commit page: `<h2>` message, author/time, summary `<p>`: `Changed files: {n} · {a} addition(s) and {d} deletion(s)` (singular/plural), then per file an `<h3>` path and a table of lines (`+`/`−`/space prefix). No per-file numeric stats.

New repository (`/new`): native select `Owner` (user + orgs they own), labels `Repository name`, `Description`, radios `Public`/`Private`, checkbox `Add a README file`, submit `Create repository`, `noValidate`. Fork page: `<h2>Create a new fork</h2>`, label `Repository name` (prefilled), submit `Create fork`. New file page: label `File name`, `<textarea aria-label="File contents">`, label `Commit message`, submit `Commit changes`.

Settings: nav links `General`, `Manage access`, `Branches`. General: text `This repository is currently {visibility}.`, button `Change visibility` → dialog with `Make {target}` and `Cancel`. Manage access: button `Add people or teams` toggles a form (selects `Grant type`, `New grant role`, input `Username or team`, submit `Add`); a table whose rows are `<tr aria-label={subject}>` with name, current role text (Read/Triage/Write/Maintain/Admin), native select `Role` and button `Save`. Branches: native select `Default branch` + button `Update default branch` → dialog `Change default branch` with `Confirm`/`Cancel`; button `Add branch protection rule` (hidden while the form is open) → form: label `Branch name pattern`, checkboxes `Require 1 approval before merging` and `Require status check: test`, submit `Create`, `Cancel`; the form closes after saving; rules list: `<p>{pattern}</p>`, `Requires {n} approval(s)`, `Required status check: {name}` per check.

Issues and PR lists: `<input type="search" aria-label="Search issues">` (or `Search pull requests`) filtering titles as you type; link `New issue` / `New pull request` (→ compare page) for signed-in users; filter bar with links `Open` and `Closed` (`?state=closed`) and counts outside the links; rows with a title link and `#n by author`. New issue: labels `Title`, `Description`, submit `Submit new issue`.

Compare page: heading `Comparing changes`; native selects `Base` and `Compare` (captions via pseudo-label) that re-compare on change; button `Compare changes`. Identical → `These branches are identical.` and the create buttons disabled. Otherwise a `<p>` `{n} commit(s)` (the only text with the word on the page), commit messages, the diff summary and diff. Writers: buttons `Create pull request` and `Create draft pull request`; clicking one replaces both with a form (labels `Title`, `Description`, submit with the same name as the clicked button, `Cancel`).

Issue / pull request page:
- Conversation (issues always; PR tab "conversation"): `<h2>` title (+ button `Edit issue title` for issues / `Edit` for PRs, opening `<input aria-label="Issue title">`, `Save issue title`, `Cancel`), state badge `Open` / `Closed` / `Merged` / `Draft`, and for PRs `<span>{author} wants to merge into <code>{base}</code> from <code>{head}</code></span>` (no word "commit"), for issues `#n opened by {author} {ago}`.
- PR tabs: links `Conversation`, `Commits`, `Files changed`. On the Commits and Files tabs the title is NOT shown (only the badge and `Pull request #n`).
- Activity heading `Activity`; the description is a `<div>` card (NOT an article) with button `Edit issue description` (`Edit description` for PRs) → `<textarea aria-label="Issue description">`, `Save issue description`; comments and reviews are `<article>`s (header with the author; reviews add `Approved` / `Changes requested` / `Reviewed`; body lines as separate `<p>`); events are `<p>` `{author} {text} {ago}`.
- PR checks (open PRs): per check `<p>{name}: {status}</p>`, `<p>Set by {by}</p>` and, for writers, a button-based combobox `{name} status` (options Pending, Success, Failure) plus button `Save status`.
- Merge box (open PRs): `This pull request is still a work in progress.` (draft) / `Merging is blocked by branch protection rules.` / `This branch has no conflicts with the base branch.`; button `Merge pull request` (disabled unless canMerge) → `Confirm merge` / `Cancel`; draft + (author or writer): button `Ready for review`. Merged PRs show `This pull request is complete.` and never another text containing "merged" besides the badge.
- Comment form (signed in): `<textarea aria-label="Comment">`, button `Comment` (disabled while blank), and for author/triage (or PR writers) `Close issue`/`Reopen issue` or `Close pull request`/`Reopen pull request`. Signed out: `Sign in to join the discussion.`.
- Sidebar: sections with pseudo-label captions and pickers (button `aria-label` = caption, visible caption via pseudo-label): `Reviewers` (PRs; author or writer; popup with `<input type="text" aria-label="Search">` querying `/api/users`, options by username; chips `<span>{name}</span>` with button `Remove {name}`), `Assignees` (same search popup), `Labels` (options = repo labels), `Milestone` (options = milestones; picking the current one clears it). Picking closes the popup; chips show plain text.
- Files tab: signed-in non-authors get button `Review changes` → form with `<textarea aria-label="Summary">`, radios `General feedback`, `Approve`, `Request changes`, submit `Submit review` (→ navigate to the conversation tab), `Cancel`. When the viewer has pending comments: `Your review in progress has {n} comment(s).` (never the word "pending"). Diff summary + diff where every non-deleted line has a button whose name comes from content `<span className="sr-only">Add comment on line {n}</span><span aria-hidden="true">＋</span>` (never aria-label: a label containing "comment" would collide with the comment textbox); it opens, under that line, `<textarea aria-label="Comment">` with `Start a review` / `Cancel`; pending comments show under their line as `<p>` with the exact text.

## File: backend/src/schema.sql
Depends on: -
Covers: all

Tables (double-quoted identifiers, `CREATE TABLE IF NOT EXISTS`): `User(id PK, username UNIQUE, email UNIQUE, password, created_at)`, `Session(token PK, user_id)`, `Org(id PK, login UNIQUE, display_name)`, `OrgMember(org_id, user_id, role, PK(org_id, user_id))`, `Team(id PK, org_id, name, parent_id NULL, UNIQUE(org_id, name))`, `TeamMember(team_id, user_id, role, PK)`, `Repo(id PK, owner, owner_type 'user'|'org', name, description DEFAULT '', visibility, default_branch, fork_of NULL, updated_at, data TEXT json, UNIQUE(owner, name))`, `Access(repo_id, subject_type, subject, role, PK(repo_id, subject_type, subject))`, `Issue(id PK, repo_id, number, kind 'issue'|'pull', title, body DEFAULT '', state, author, created_at, data TEXT json, UNIQUE(repo_id, number))`.

## File: backend/src/lib.ts
Depends on: backend/src/schema.sql
Covers: all

Shared helpers and types: `Db`, `User`, `Commit {sha, message, author, date, changes: {path, before|null, after|null}[]}`, `Branch {files: Record<path, content>, commits: sha[]}`, `Protection {pattern, approvals, checks}`, `RepoData {branches, commits: Record<sha, Commit>, protections, labels, milestones}` (stored in Repo.data), `RepoRow`, `IssueData {labels, milestone, assignees, timeline, base?, head?, draft?, reviewers?, pending?: Record<username, {path, line, body}[]>, checks?, merged?: FileDiff[], mergedCommits?: Commit[]}` (stored in Issue.data), `IssueRow`, `DiffLine`, `FileDiff`. Functions: `rank(role)` (read 1 … admin 5), `now()`, `sha()` (40 hex), `id()`, `hashPassword`/`checkPassword` (scrypt with salt), `readToken(req)`, `currentUser(db, req)`, `requireUser(db, req, res)` (401 `Sign in to continue`), `userByLogin(db, login)` (username or email, case-insensitive), `orgByLogin`, `orgRole(db, orgId, user)`, `repoLevel(db, repo, user)` (Permissions), `repoData`, `findRepo(db, owner, name)` (case-insensitive), `saveRepo(db, repo, data, extra)` (also updated_at), `repoSummary(db, repo)`, `visibleRepos(db, user)`, `diffText(before, after)` (LCS on lines, trailing newline ignored), `fileDiff(path, before, after)`, `compareTrees(base, head)` (changed paths sorted), `compareBranches(data, base, head)` → `{ commits, files, identical }` or null, `validName(name)` (username rule), `validBranch(name)` (`[A-Za-z0-9._/-]+`, no `..`, no leading/trailing `/`, no leading `-`, no trailing `.` or `.lock`).

## File: backend/src/seed.ts
Depends on: backend/src/lib.ts
Covers: all

`export function seed(db)`: return when any User exists; insert everything in the Seed data section. Build repository histories with a helper `history(steps)` where each step `{ branch, from?, message, author, age (days ago), files: Record<path, content | null> }` creates the branch from `from` (copying files and commit list) on first use and appends one commit recording before/after per path. Deterministic fake shas are fine. Issues and pull requests of a repository share ONE number sequence (UNIQUE(repo_id, number)): keep a single counter, issues get 1–11 and pull requests continue at 12, 13, …; never restart at 1 for pull requests. Issue/PR `created_at` decreases with the number so newest-first lists are stable.

## File: backend/src/routes-accounts.ts
Depends on: backend/src/lib.ts
Covers: REQ-1.1.1, REQ-1.1.2, REQ-1.1.3, REQ-1.2, REQ-1.3

`export function registerAccountRoutes(app, db)`: session, users, password reset, `PUT /api/me/password`, `GET /api/users`, as in the API section. The session cookie is `session={token}; Path=/; HttpOnly; SameSite=Lax` (cleared with `Max-Age=0`).

## File: backend/src/routes-orgs.ts
Depends on: backend/src/lib.ts
Covers: REQ-2.1.1, REQ-2.1.2, REQ-2.2.1, REQ-2.2.2, REQ-2.2.3, REQ-2.2.4

`export function registerOrgRoutes(app, db)`: `GET /api/me/orgs`, `POST /api/orgs`, `GET /api/orgs/:org` and the member and team endpoints of the API section, with the permission checks (owner for org members; org owner or team maintainer for teams; members for creating teams).

## File: backend/src/routes-repos.ts
Depends on: backend/src/lib.ts
Covers: REQ-2.3, REQ-3.1, REQ-3.2.1, REQ-3.2.2, REQ-3.3, REQ-3.4, REQ-4.1, REQ-4.2.1, REQ-4.2.2, REQ-4.2.3, REQ-4.3.1, REQ-4.3.2, REQ-4.3.3, REQ-4.4, REQ-6.1, REQ-6.2.2

`export function registerRepoRoutes(app, db)`: `GET /api/home`, `GET /api/search`, `POST /api/repos` and every `/api/repos/:owner/:repo` endpoint of the API section except issues/PRs. Helper `loadRepo(req, res, min)` → `{ repo, user, level, data }` or responds 404 (invisible) / 401 / 403. The team-existence check for team grants looks the team up in the owning organization.

## File: backend/src/routes-issues.ts
Depends on: backend/src/lib.ts
Covers: REQ-5.1.1, REQ-5.1.2, REQ-5.2.1, REQ-5.2.2, REQ-5.2.3, REQ-5.3.1, REQ-5.3.2, REQ-5.3.3, REQ-5.4, REQ-6.1, REQ-6.2.1, REQ-6.2.3, REQ-6.2.4, REQ-6.3.1, REQ-6.3.2, REQ-6.3.3, REQ-6.3.4, REQ-6.4, REQ-6.5, REQ-6.6

`export function registerIssueRoutes(app, db)`: issues and pull-request endpoints of the API section, `mergeStatus` per the Permissions section, merge, reviews, pending comments, checks. Merged PRs report their stored diff and commits.

## File: backend/src/routes.ts
Depends on: backend/src/routes-accounts.ts, backend/src/routes-orgs.ts, backend/src/routes-repos.ts, backend/src/routes-issues.ts
Covers: all

`export function registerRoutes(app, db)` calling the four register functions.

## File: frontend/src/style.css
Depends on: -
Covers: all

`@import "tailwindcss";`, `body { margin: 0; font-family: system-ui, sans-serif; }`, `.pseudo-label::before { content: attr(data-label); }`, and a standard `.sr-only` rule (1px clipped absolute box).

## File: frontend/src/session.ts
Depends on: -
Covers: all

Module-level `user` + `loaded` with listeners: `refreshSession()`, `signIn(login, password)` (POST /api/session, sets user on success, returns the result), `signOut()`, `useSession()` → `{ user, loaded }` (subscribes; triggers the first refresh).

## File: frontend/src/ui.tsx
Depends on: -
Covers: all

Tailwind class strings `btn, primary, danger, input, card, linkClass`; `ago(iso)` ("3 days ago", "1 minute ago"); `Message({ text, tone })` (`role="alert"` for errors, `role="status"` for success, nothing when empty); `useOutside(open, close)` ref hook (outside mousedown, listener added after 0 ms); `Combo` (button `role="combobox"` + listbox/options only while open); `Select({ label, value, options, onChange })` (native select, `aria-label`, options `<option value label />` without children); `Dialog({ title, children })` (overlay with `role="dialog" aria-label={title}` and an h2); `Field({ label, children })` (`<label>` text + child).

## File: frontend/src/account.tsx
Depends on: frontend/src/session.ts, frontend/src/ui.tsx
Covers: REQ-1.1.1, REQ-1.1.2, REQ-1.1.3, REQ-1.3

`Login`, `Signup`, `PasswordReset`, `AccountSettings`, `PasswordSettings` per the page contract. Settings pages show `Sign in to continue.` when signed out.

## File: frontend/src/orgs.tsx
Depends on: frontend/src/session.ts, frontend/src/ui.tsx
Covers: REQ-2.1.1, REQ-2.1.2, REQ-2.2.1, REQ-2.2.2, REQ-2.2.3, REQ-2.2.4

`YourOrgs`, `NewOrg`, `OrgPage({ org, tab })` (loads `/api/orgs/:org` on mount and on every tab change, keeps the previous data while loading; shell and nav render immediately; Teams tab renders its `New team` link even before data), `NewTeam({ org })`, `TeamPage({ org, team, tab })` (same loading rule; shell and nav before data).

## File: frontend/src/home.tsx
Depends on: frontend/src/session.ts, frontend/src/ui.tsx
Covers: REQ-3.1, REQ-3.2.1, REQ-4.2.3

`Home` (reloads when the session user changes), `NewRepo`, `Highlight({ text, query })` (case-insensitive `<mark>` wrapping), `SearchPage` per the page contract.

## File: frontend/src/repo-shared.tsx
Depends on: frontend/src/ui.tsx
Covers: all

Types `RepoSummary`, `RepoInfo` (the GET repo response), `repoPath(repo)`, `useRepo(owner, repo, branch, page)` (reloads when branch or page changes, keeps previous info), `RepoShell({ owner, name, info | null, children })` per the contract.

## File: frontend/src/diff.tsx
Depends on: -
Covers: REQ-4.2.2, REQ-6.2.2, REQ-6.3.2, REQ-6.3.3

Types `DiffLine`, `FileDiff`; `DiffSummary({ files })`; `DiffView({ files, onComment?, extra? })` — per file `<section>` with `<h3>` path and a table; columns: old number, new number (both aria-hidden), the add-comment button cell (when `onComment` and the line is not a deletion), and the code cell `{"+"|"−"|" "} {text}`; when `extra(path, line)` returns content, render it in a following full-width row.

## File: frontend/src/code.tsx
Depends on: frontend/src/repo-shared.tsx, frontend/src/diff.tsx, frontend/src/home.tsx, frontend/src/ui.tsx
Covers: REQ-3.2.2, REQ-3.2.3, REQ-3.3, REQ-4.1, REQ-4.2.1, REQ-4.2.2, REQ-4.3.1, REQ-4.3.2, REQ-4.4

`BranchSelector`, `CloneMenu`, `AddFileMenu`, `CodeView({ info, reload })`, `BlobView({ info })`, `Commits({ info })`, `CommitView({ info, sha })`, `NewFile({ info })`, `ForkForm({ info })` per the page contract.

## File: frontend/src/repo-settings.tsx
Depends on: frontend/src/repo-shared.tsx, frontend/src/ui.tsx
Covers: REQ-2.3, REQ-3.4, REQ-4.3.3, REQ-6.1

`Settings({ info, tab, reload })` with `GeneralSettings`, `AccessSettings` (per-row draft role state; Save PUTs and reloads), `BranchSettings` per the page contract. Non-admins: `Access denied`.

## File: frontend/src/issues.tsx
Depends on: frontend/src/repo-shared.tsx, frontend/src/diff.tsx, frontend/src/ui.tsx
Covers: REQ-5.1.1, REQ-5.2.1, REQ-6.2.1, REQ-6.2.2, REQ-6.2.3, REQ-6.2.4

`IssueList({ info, kind })`, `NewIssue({ info })`, `Compare({ info })` per the page contract (initial base/head from the URL, default branch otherwise).

## File: frontend/src/issue-view.tsx
Depends on: frontend/src/repo-shared.tsx, frontend/src/diff.tsx, frontend/src/ui.tsx
Covers: REQ-5.1.2, REQ-5.2.2, REQ-5.2.3, REQ-5.3.1, REQ-5.3.2, REQ-5.3.3, REQ-5.4, REQ-6.1, REQ-6.2.4, REQ-6.3.1, REQ-6.3.2, REQ-6.3.3, REQ-6.3.4, REQ-6.4, REQ-6.5, REQ-6.6

`IssueView({ info, number, tab })` (tab: conversation | commits | files) per the page contract, with internal `Picker` (searchable popups query `/api/users?q=`; effect dependencies must not include a fresh array literal) and `SideSection`. Every mutation PATCHes/POSTs then reloads the issue.

## File: frontend/src/repo.tsx
Depends on: frontend/src/repo-shared.tsx, frontend/src/code.tsx, frontend/src/repo-settings.tsx, frontend/src/issues.tsx, frontend/src/issue-view.tsx
Covers: all

`RepoRoutes({ owner, repo, rest })`: `page = rest.join("/") + location.search`; `useRepo(owner, repo, ?branch, page)`; missing → `Repository not found.`; no info yet → shell with "Loading…"; dispatch `rest` per the Routes section; render `<RepoShell …><div key={page}>{body}</div></RepoShell>`.

## File: frontend/src/App.tsx
Depends on: frontend/src/session.ts, frontend/src/ui.tsx, frontend/src/account.tsx, frontend/src/orgs.tsx, frontend/src/home.tsx, frontend/src/repo.tsx
Covers: all

`Header` per the page contract and `App`: until the session has loaded show "Loading…"; then render the page for the path with the remount key from the Shared context (`pageKey(path, search)`); reserved first segments `login, signup, password_reset, settings, organizations, orgs, new, search`; a single unknown segment redirects to `/orgs/{segment}`; two or more segments are repository routes.
