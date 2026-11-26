// Seed world taken from the test helper (tests/support/e2e.ts) and the requirement text.
import type { Db, IssueData, RepoData, Commit } from "./lib.js";
import { hashPassword } from "./lib.js";

const PASSWORD = "Valid-password-123!";
const SPECIAL_EMAILS: Record<string, string> = { "alice-dev": "alice.dev@example.test" };
const USERS = [
  "alice-dev", "password-change-success", "password-change-invalid", "password-change-required", "recovery-visibility",
  "recovery-invalid-code", "recovery-success", "org-owner", "new-member", "existing-member", "org-member", "protected-member",
  "team-maintainer", "collaborator", "repo-owner", "repo-admin", "visibility-admin", "fork-user", "branch-contributor",
  "default-branch-admin", "default-branch-viewer", "file-contributor", "issue-author", "issue-commenter", "issue-editor",
  "issue-viewer", "protection-admin", "protection-viewer", "pr-author", "pr-contributor", "pr-maintainer", "pr-reviewer",
  "pr-viewer", "draft-author", "bob-reviewer", "acme-bot",
];

const daysAgo = (n: number) => new Date(Date.now() - n * 86400000).toISOString();
let shaCounter = 0;
const fakeSha = () => (++shaCounter).toString(16).padStart(4, "0") + "a1b2c3d4e5f60718293a4b5c6d7e8f9012345678".slice(0, 36);

type Built = { data: RepoData; head: Record<string, string> };

/** Builds history: each step is a commit applied on top of the previous files of the given branch. */
function history(steps: { branch: string; from?: string; message: string; author: string; age: number; files: Record<string, string | null> }[]): RepoData {
  const data: RepoData = { branches: {}, commits: {}, protections: [], labels: ["bug", "documentation", "enhancement"], milestones: ["v1.0", "v2.0"] };
  for (const step of steps) {
    if (!data.branches[step.branch]) {
      const source = step.from ? data.branches[step.from] : undefined;
      data.branches[step.branch] = { files: { ...(source?.files ?? {}) }, commits: [...(source?.commits ?? [])] };
    }
    const branch = data.branches[step.branch];
    if (!step.message) continue;
    const commit: Commit = { sha: fakeSha(), message: step.message, author: step.author, date: daysAgo(step.age), changes: [] };
    for (const [path, content] of Object.entries(step.files)) {
      commit.changes.push({ path, before: branch.files[path] ?? null, after: content });
      if (content === null) delete branch.files[path];
      else branch.files[path] = content;
    }
    data.commits[commit.sha] = commit;
    branch.commits.push(commit.sha);
  }
  return data;
}

const SEARCH_V1 = "export function findItems(items: string[], query: string) {\n  return items.filter(item => item.includes(query));\n}\n";
const SEARCH_V2 = "export function findItems(items: string[], query: string) {\n  const needle = query.trim().toLowerCase();\n  return items.filter(item => item.toLowerCase().includes(needle));\n}\n";
const SEARCH_V3 = "export function findItems(items: string[], query: string) {\n  const needle = query.trim().toLowerCase();\n  const found = items.filter(item => item.toLowerCase().includes(needle));\n  return found.sort((a, b) => a.localeCompare(b));\n}\n";

function acmeDocs(): RepoData {
  const data = history([
    { branch: "main", message: "Initial import", author: "acme-bot", age: 30, files: { "LICENSE": "MIT License\n", "src/index.ts": "export const name = \"acme\";\n", "src/search.ts": SEARCH_V1 } },
    { branch: "main", message: "Document search flow", author: "alice-dev", age: 3, files: { "src/README.md": "Document search flow\n", "src/search.ts": SEARCH_V2 } },
    { branch: "feature-search", from: "main", message: "Sort matching items", author: "bob-reviewer", age: 2, files: { "src/search.ts": SEARCH_V3 } },
    { branch: "draft-feature", from: "main", message: "Draft onboarding text", author: "draft-author", age: 1, files: { "docs/onboarding.md": "Welcome to Acme.\nRead the guide first.\n" } },
  ]);
  for (let i = 1; i <= 12; i++) {
    const branch = `pr-branch-${i}`;
    data.branches[branch] = { files: { ...data.branches["main"].files }, commits: [...data.branches["main"].commits] };
    const commit: Commit = { sha: fakeSha(), message: `Update onboarding notes part ${i}`, author: "pr-author", date: daysAgo(1), changes: [] };
    const before = data.branches[branch].files["src/search.ts"];
    commit.changes.push({ path: "src/search.ts", before, after: SEARCH_V3 });
    data.branches[branch].files["src/search.ts"] = SEARCH_V3;
    data.commits[commit.sha] = commit;
    data.branches[branch].commits.push(commit.sha);
  }
  data.protections = [{ pattern: "main", approvals: 1, checks: ["test"] }];
  return data;
}

function simple(extra: { branch: string; from?: string; message: string; author: string; age: number; files: Record<string, string | null> }[] = []): RepoData {
  return history([{ branch: "main", message: "Initial import", author: "acme-bot", age: 20, files: { "README.md": "Demo repository\n", "notes.txt": "First notes\n" } }, ...extra]);
}

export function seed(db: Db): void {
  if (db.prepare('SELECT 1 FROM "User" LIMIT 1').get()) return;
  const hash = hashPassword(PASSWORD);
  const insertUser = db.prepare('INSERT INTO "User" ("username", "email", "password", "created_at") VALUES (?, ?, ?, ?)');
  const ids: Record<string, number> = {};
  for (const name of USERS) ids[name] = Number(insertUser.run(name, SPECIAL_EMAILS[name] ?? `${name}@example.test`, hash, daysAgo(60)).lastInsertRowid);

  const org = Number(db.prepare('INSERT INTO "Org" ("login", "display_name") VALUES (?, ?)').run("acme-demo", "Acme Demo").lastInsertRowid);
  const member = db.prepare('INSERT INTO "OrgMember" ("org_id", "user_id", "role") VALUES (?, ?, ?)');
  member.run(org, ids["org-owner"], "owner");
  for (const name of ["existing-member", "org-member", "protected-member", "team-maintainer", "bob-reviewer", "repo-admin"]) member.run(org, ids[name], "member");

  const team = db.prepare('INSERT INTO "Team" ("org_id", "name", "parent_id") VALUES (?, ?, ?)');
  const platform = Number(team.run(org, "platform-team", null).lastInsertRowid);
  const frontend = Number(team.run(org, "frontend-team", platform).lastInsertRowid);
  team.run(org, "frontend-child", frontend);
  team.run(org, "access-role-team", null);
  db.prepare('INSERT INTO "TeamMember" ("team_id", "user_id", "role") VALUES (?, ?, ?)').run(frontend, ids["team-maintainer"], "maintainer");

  const insertRepo = db.prepare('INSERT INTO "Repo" ("owner", "owner_type", "name", "description", "visibility", "default_branch", "fork_of", "updated_at", "data") VALUES (?, ?, ?, ?, ?, \'main\', ?, ?, ?)');
  const repo = (owner: string, type: string, name: string, description: string, visibility: string, data: RepoData, forkOf: number | null = null) =>
    Number(insertRepo.run(owner, type, name, description, visibility, forkOf, daysAgo(1), JSON.stringify(data)).lastInsertRowid);
  const docs = repo("acme-demo", "org", "acme-docs", "Acme documentation and search helpers", "public", acmeDocs());
  repo("acme-demo", "org", "secret-research", "Internal research notes", "private", simple());
  const visibility = repo("acme-demo", "org", "visibility-demo", "Visibility settings demo", "public", simple());
  const branches = repo("acme-demo", "org", "branch-switch-demo", "Branch switching demo", "public",
    simple([{ branch: "feature-search", from: "main", message: "Add branch notes", author: "alice-dev", age: 5, files: { "main-only.md": "Only on this branch\n" } }]));
  const defaults = repo("acme-demo", "org", "default-branch-demo", "Default branch demo", "public",
    simple([{ branch: "release", from: "main", message: "Prepare release", author: "alice-dev", age: 4, files: { "RELEASE.md": "Release notes\n" } }]));
  const files = repo("acme-demo", "org", "file-management-demo", "File editing demo", "public", simple());
  const protection = repo("acme-demo", "org", "branch-protection-demo", "Branch protection demo", "public", simple());
  repo("repo-owner", "user", "acme-docs", "Personal documentation", "private", simple());
  repo("fork-user", "user", "acme-docs-fork", "Fork of acme-docs", "private", acmeDocs(), docs);

  const access = db.prepare('INSERT INTO "Access" ("repo_id", "subject_type", "subject", "role") VALUES (?, ?, ?, ?)');
  const grants: [number, string, string, string][] = [
    [docs, "user", "repo-admin", "admin"], [docs, "user", "issue-editor", "triage"], [docs, "user", "issue-viewer", "read"],
    [docs, "user", "pr-contributor", "write"], [docs, "user", "pr-maintainer", "maintain"], [docs, "user", "pr-reviewer", "write"],
    [docs, "user", "pr-author", "write"], [docs, "user", "protection-admin", "admin"], [docs, "user", "draft-author", "write"],
    [docs, "user", "pr-viewer", "read"], [docs, "team", "frontend-team", "write"], [docs, "team", "access-role-team", "write"],
    [visibility, "user", "visibility-admin", "admin"], [visibility, "user", "collaborator", "write"],
    [branches, "user", "branch-contributor", "write"],
    [defaults, "user", "default-branch-admin", "admin"], [defaults, "user", "default-branch-viewer", "read"],
    [files, "user", "file-contributor", "write"],
    [protection, "user", "protection-admin", "admin"], [protection, "user", "protection-viewer", "read"],
  ];
  for (const g of grants) access.run(...g);

  let number = 0;
  const insertIssue = db.prepare('INSERT INTO "Issue" ("repo_id", "number", "kind", "title", "body", "state", "author", "created_at", "data") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)');
  const issue = (title: string, body: string, state = "open", author = "alice-dev") => {
    const data: IssueData = { labels: [], milestone: "", assignees: [], timeline: [] };
    insertIssue.run(docs, ++number, "issue", title, body, state, author, daysAgo(10 - number / 10), JSON.stringify(data));
  };
  issue("Improve onboarding", "Describe the onboarding improvement.");
  issue("Legacy welcome text", "The old welcome text is no longer used.", "closed");
  issue("Closable onboarding issue", "Close this issue when the onboarding is done.");
  issue("Protected onboarding issue", "Only triagers can change the state of this issue.");
  issue("Commentable onboarding issue", "Share feedback on the onboarding flow.");
  issue("Comment validation issue", "Blank feedback is rejected.");
  issue("Milestone onboarding issue", "Plan this work for a release.");
  issue("Labelable onboarding issue", "Classify this onboarding work.");
  issue("Editable onboarding issue", "Initial description of the onboarding work.");
  issue("Original issue title", "This title must stay unchanged when an edit is invalid.");
  issue("Assignable onboarding issue", "Pick an owner for this onboarding work.");

  const pr = (title: string, head: string, options: Partial<IssueData> & { author?: string; body?: string } = {}) => {
    const data: IssueData = {
      labels: [], milestone: "", assignees: [], timeline: [], base: "main", head, draft: options.draft ?? false,
      reviewers: [], pending: {}, checks: options.checks ?? [{ name: "test", status: "Success", by: "acme-bot" }],
    };
    if (options.timeline) data.timeline = options.timeline;
    insertIssue.run(docs, ++number, "pull", title, options.body ?? "Updates the onboarding material.", "open", options.author ?? "pr-author", daysAgo(5 - number / 10), JSON.stringify(data));
  };
  pr("Improve onboarding", "pr-branch-1");
  pr("Overview onboarding PR", "pr-branch-2");
  pr("Public onboarding PR", "pr-branch-3");
  pr("Reviewable onboarding PR", "pr-branch-4");
  pr("Pending review onboarding PR", "pr-branch-5");
  pr("Reviewer request onboarding PR", "pr-branch-6");
  pr("Mergeable onboarding PR", "pr-branch-7", { timeline: [{ id: "seed-approval", type: "review", author: "bob-reviewer", body: "", at: daysAgo(1), state: "approved" }] });
  pr("Blocked onboarding PR", "pr-branch-8");
  pr("Closable onboarding PR", "pr-branch-9");
  pr("Protected onboarding PR", "pr-branch-10", { author: "alice-dev" });
  pr("Change request onboarding PR", "pr-branch-11");
  pr("Protection status onboarding PR", "pr-branch-12", { checks: [{ name: "test", status: "Pending", by: "acme-bot" }] });
  pr("Draft onboarding update", "draft-feature", { draft: true, author: "draft-author" });
}
