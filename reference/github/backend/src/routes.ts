// REST API for the GitHub-like collaboration platform. Errors are JSON { error } (or { errors } for forms).
import type { Express, Request, Response } from "express";
import { randomBytes } from "node:crypto";
import {
  checkPassword, compareBranches, compareTrees, currentUser, fileDiff, findRepo, hashPassword, id, now, orgByLogin, orgRole, rank,
  repoData, repoLevel, repoSummary, requireUser, saveRepo, sha, userByLogin, validBranch, validName, visibleRepos,
  type Commit, type Db, type IssueData, type IssueRow, type RepoData, type RepoRow, type User,
} from "./lib.js";

const PASSWORD_RULE = (p: string) => p.length >= 12 && p.length <= 128 && /[A-Z]/.test(p) && /[a-z]/.test(p) && /\d/.test(p) && /[^A-Za-z0-9]/.test(p) && !/\s/.test(p);
const EMAIL_RULE = (e: string) => {
  const v = e.trim();
  const parts = v.split("@");
  if (parts.length !== 2 || v.length > 254 || !parts[0]) return false;
  const labels = parts[1].split(".");
  return labels.length >= 2 && labels.every(l => l.length > 0);
};
const RESET_CODE = "123456";

export function registerRoutes(app: Express, db: Db): void {
  const bad = (res: Response, error: string, status = 400) => { res.status(status).json({ error }); };

  // ------------------------------------------------------------ accounts and sessions

  app.get("/api/session", (req, res) => { res.json({ user: currentUser(db, req) }); });

  app.post("/api/session", (req, res) => {
    const user = userByLogin(db, String(req.body?.login ?? ""));
    if (!user || !checkPassword(String(req.body?.password ?? ""), user.password)) return bad(res, "Invalid credentials", 401);
    const token = randomBytes(24).toString("hex");
    db.prepare('INSERT INTO "Session" ("token", "user_id") VALUES (?, ?)').run(token, user.id);
    res.setHeader("Set-Cookie", `session=${token}; Path=/; HttpOnly; SameSite=Lax`);
    res.json({ user: { id: user.id, username: user.username, email: user.email } });
  });

  app.delete("/api/session", (req, res) => {
    const token = (req.headers.cookie ?? "").split(";").map(s => s.trim()).find(s => s.startsWith("session="))?.slice(8);
    if (token) db.prepare('DELETE FROM "Session" WHERE "token" = ?').run(decodeURIComponent(token));
    res.setHeader("Set-Cookie", "session=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0");
    res.json({ ok: true });
  });

  app.post("/api/users", (req, res) => {
    const username = String(req.body?.username ?? "").trim();
    const email = String(req.body?.email ?? "").trim();
    const password = String(req.body?.password ?? "");
    const confirm = String(req.body?.confirm ?? "");
    const errors: string[] = [];
    if (!(username.length <= 39 && validName(username))) errors.push("Username format is invalid");
    else if (db.prepare('SELECT 1 FROM "User" WHERE lower("username") = lower(?)').get(username)) errors.push("Username already exists");
    if (!EMAIL_RULE(email)) errors.push("Email format is invalid");
    else if (db.prepare('SELECT 1 FROM "User" WHERE lower("email") = lower(?)').get(email)) errors.push("Email already exists");
    if (!PASSWORD_RULE(password)) errors.push("Password requirements are not satisfied");
    else if (password !== confirm) errors.push("Passwords do not match");
    if (!req.body?.agree) errors.push("Agree to terms is required");
    if (errors.length) { res.status(400).json({ errors }); return; }
    db.prepare('INSERT INTO "User" ("username", "email", "password", "created_at") VALUES (?, ?, ?, ?)').run(username, email.toLowerCase(), hashPassword(password), now());
    res.status(201).json({ ok: true });
  });

  // The local product has no mail delivery: every request shows the fixed code, so the response
  // never reveals whether the address belongs to an account.
  app.post("/api/password-reset", (_req, res) => { res.json({ code: RESET_CODE }); });

  app.post("/api/password-reset/confirm", (req, res) => {
    const password = String(req.body?.password ?? "");
    if (String(req.body?.code ?? "").trim() !== RESET_CODE) return bad(res, "Verification code is invalid");
    if (!PASSWORD_RULE(password)) return bad(res, "Password requirements are not satisfied");
    if (password !== String(req.body?.confirm ?? "")) return bad(res, "Passwords do not match");
    const user = userByLogin(db, String(req.body?.email ?? ""));
    if (user) {
      db.prepare('UPDATE "User" SET "password" = ? WHERE "id" = ?').run(hashPassword(password), user.id);
      db.prepare('DELETE FROM "Session" WHERE "user_id" = ?').run(user.id);
    }
    res.json({ ok: true });
  });

  app.put("/api/me/password", (req, res) => {
    const user = requireUser(db, req, res);
    if (!user) return;
    const current = String(req.body?.current ?? "");
    const password = String(req.body?.password ?? "");
    const stored = db.prepare('SELECT "password" FROM "User" WHERE "id" = ?').get(user.id) as { password: string };
    if (!current) return bad(res, "Current password is required");
    if (!checkPassword(current, stored.password)) return bad(res, "Current password is incorrect");
    if (!PASSWORD_RULE(password)) return bad(res, "Password requirements are not satisfied");
    if (password !== String(req.body?.confirm ?? "")) return bad(res, "Passwords do not match");
    db.prepare('UPDATE "User" SET "password" = ? WHERE "id" = ?').run(hashPassword(password), user.id);
    res.json({ ok: true });
  });

  app.get("/api/users", (req, res) => {
    const q = String(req.query.q ?? "").trim().toLowerCase();
    const rows = db.prepare('SELECT "username" FROM "User" WHERE lower("username") LIKE ? ORDER BY "username" LIMIT 20').all(`%${q}%`) as { username: string }[];
    res.json({ users: rows.map(r => r.username) });
  });

  // ------------------------------------------------------------ home and search

  app.get("/api/home", (req, res) => {
    const user = currentUser(db, req);
    const orgs = db.prepare('SELECT "login", "display_name" FROM "Org" ORDER BY "id"').all() as { login: string; display_name: string }[];
    const repos = visibleRepos(db, user);
    // The featured repository is the readable repository with the most issues and pull requests.
    let featured: unknown = null;
    let best = -1;
    for (const repo of repos) {
      const count = (db.prepare('SELECT COUNT(*) AS n FROM "Issue" WHERE "repo_id" = ?').get(repo.id) as { n: number }).n;
      if (count > best) { best = count; featured = repo; }
    }
    let feature = null;
    if (featured && best > 0) {
      const repo = featured as RepoRow;
      const data = repoData(repo);
      const items = db.prepare('SELECT "number", "title", "kind" FROM "Issue" WHERE "repo_id" = ? ORDER BY "kind" ASC, "number"').all(repo.id) as { number: number; title: string; kind: string }[];
      const branch = data.branches[repo.default_branch];
      const commits = (branch?.commits ?? []).slice(-5).reverse().map(s => ({ sha: s, message: data.commits[s].message }));
      feature = { owner: repo.owner, name: repo.name, base: repo.default_branch, compareHead: Object.keys(data.branches).find(b => b !== repo.default_branch && !b.startsWith("pr-branch") && !b.startsWith("draft")) ?? null, items, commits };
    }
    res.json({ orgs: orgs.map(o => ({ login: o.login, displayName: o.display_name })), repos: repos.map(r => repoSummary(db, r)), featured: feature });
  });

  app.get("/api/search", (req, res) => {
    const user = currentUser(db, req);
    const q = String(req.query.q ?? "").trim();
    const scope = String(req.query.repo ?? "");
    const needle = q.toLowerCase();
    if (scope) {
      const [owner, name] = scope.split("/");
      const repo = findRepo(db, owner, name);
      if (!repo || repoLevel(db, repo, user) < 1) return bad(res, "Repository not found", 404);
      const data = repoData(repo);
      const files = data.branches[repo.default_branch]?.files ?? {};
      const code = needle ? Object.entries(files).flatMap(([path, content]) => {
        const line = content.split("\n").find(l => l.toLowerCase().includes(needle));
        return line !== undefined || path.toLowerCase().includes(needle) ? [{ path, line: line ?? "" }] : [];
      }) : [];
      const repos = needle && (repo.name.toLowerCase().includes(needle) || repo.description.toLowerCase().includes(needle)) ? [repoSummary(db, repo)] : [];
      res.json({ repos, code, scope: { owner: repo.owner, name: repo.name } });
      return;
    }
    const repos = needle ? visibleRepos(db, user).filter(r => r.name.toLowerCase().includes(needle) || `${r.owner}/${r.name}`.toLowerCase().includes(needle) || r.description.toLowerCase().includes(needle)) : [];
    res.json({ repos: repos.map(r => repoSummary(db, r)), code: [], scope: null });
  });

  // ------------------------------------------------------------ organizations and teams

  app.get("/api/me/orgs", (req, res) => {
    const user = requireUser(db, req, res);
    if (!user) return;
    const rows = db.prepare('SELECT o."login", o."display_name", m."role" FROM "OrgMember" m JOIN "Org" o ON o."id" = m."org_id" WHERE m."user_id" = ? ORDER BY o."id"').all(user.id) as { login: string; display_name: string; role: string }[];
    res.json({ orgs: rows.map(r => ({ login: r.login, displayName: r.display_name, role: r.role })) });
  });

  app.post("/api/orgs", (req, res) => {
    const user = requireUser(db, req, res);
    if (!user) return;
    const login = String(req.body?.login ?? "").trim();
    const display = String(req.body?.displayName ?? "").trim() || login;
    if (!login) return bad(res, "Organization name is required");
    if (!(login.length <= 39 && validName(login))) return bad(res, "Organization name format is invalid");
    if (orgByLogin(db, login) || db.prepare('SELECT 1 FROM "User" WHERE lower("username") = lower(?)').get(login)) return bad(res, "Organization name already exists");
    const orgId = Number(db.prepare('INSERT INTO "Org" ("login", "display_name") VALUES (?, ?)').run(login, display).lastInsertRowid);
    db.prepare('INSERT INTO "OrgMember" ("org_id", "user_id", "role") VALUES (?, ?, \'owner\')').run(orgId, user.id);
    res.status(201).json({ login });
  });

  const loadOrg = (req: Request, res: Response) => {
    const org = orgByLogin(db, String(req.params.org));
    if (!org) { bad(res, "Organization not found", 404); return null; }
    return org;
  };

  app.get("/api/orgs/:org", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const user = currentUser(db, req);
    const role = orgRole(db, org.id, user);
    const all = db.prepare('SELECT * FROM "Repo" WHERE "owner_type" = \'org\' AND lower("owner") = lower(?) ORDER BY "id"').all(org.login) as RepoRow[];
    const repos = all.filter(r => repoLevel(db, r, user) >= 1).map(r => repoSummary(db, r));
    const denied = role ? all.filter(r => repoLevel(db, r, user) < 1).map(r => r.name) : [];
    const members = db.prepare('SELECT u."username", m."role" FROM "OrgMember" m JOIN "User" u ON u."id" = m."user_id" WHERE m."org_id" = ? ORDER BY m."role" DESC, u."username"').all(org.id);
    const teams = role ? db.prepare('SELECT "name" FROM "Team" WHERE "org_id" = ? ORDER BY "name"').all(org.id) : [];
    res.json({ org: { login: org.login, displayName: org.display_name }, role, repos, denied, members, teams });
  });

  app.post("/api/orgs/:org/members", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const user = requireUser(db, req, res);
    if (!user) return;
    if (orgRole(db, org.id, user) !== "owner") return bad(res, "Only organization owners can add members", 403);
    const target = userByLogin(db, String(req.body?.login ?? ""));
    if (!target) return bad(res, "Account not found", 404);
    if (orgRole(db, org.id, target)) return bad(res, "Account is already a member");
    const role = String(req.body?.role ?? "member") === "owner" ? "owner" : "member";
    db.prepare('INSERT INTO "OrgMember" ("org_id", "user_id", "role") VALUES (?, ?, ?)').run(org.id, target.id, role);
    res.status(201).json({ ok: true });
  });

  app.delete("/api/orgs/:org/members/:username", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const user = requireUser(db, req, res);
    if (!user) return;
    if (orgRole(db, org.id, user) !== "owner") return bad(res, "Only organization owners can remove members", 403);
    const target = userByLogin(db, String(req.params.username));
    if (!target) return bad(res, "Account not found", 404);
    db.prepare('DELETE FROM "OrgMember" WHERE "org_id" = ? AND "user_id" = ?').run(org.id, target.id);
    db.prepare('DELETE FROM "TeamMember" WHERE "user_id" = ? AND "team_id" IN (SELECT "id" FROM "Team" WHERE "org_id" = ?)').run(target.id, org.id);
    res.json({ ok: true });
  });

  type TeamRow = { id: number; org_id: number; name: string; parent_id: number | null };
  const teamOf = (orgId: number, name: string) => db.prepare('SELECT * FROM "Team" WHERE "org_id" = ? AND lower("name") = lower(?)').get(orgId, name) as TeamRow | undefined;
  const canManageTeam = (orgId: number, team: TeamRow, user: User | null) => {
    if (!user) return false;
    if (orgRole(db, orgId, user) === "owner") return true;
    const row = db.prepare('SELECT "role" FROM "TeamMember" WHERE "team_id" = ? AND "user_id" = ?').get(team.id, user.id) as { role: string } | undefined;
    return row?.role === "maintainer";
  };

  app.post("/api/orgs/:org/teams", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const user = requireUser(db, req, res);
    if (!user) return;
    if (!orgRole(db, org.id, user)) return bad(res, "Only organization members can create teams", 403);
    const name = String(req.body?.name ?? "").trim();
    if (!validName(name)) return bad(res, "Team name is invalid");
    if (teamOf(org.id, name)) return bad(res, "Team name already exists");
    const teamId = Number(db.prepare('INSERT INTO "Team" ("org_id", "name", "parent_id") VALUES (?, ?, NULL)').run(org.id, name).lastInsertRowid);
    db.prepare('INSERT INTO "TeamMember" ("team_id", "user_id", "role") VALUES (?, ?, \'maintainer\')').run(teamId, user.id);
    res.status(201).json({ name });
  });

  app.get("/api/orgs/:org/teams/:team", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const team = teamOf(org.id, String(req.params.team));
    if (!team) return bad(res, "Team not found", 404);
    const user = currentUser(db, req);
    const parent = team.parent_id ? (db.prepare('SELECT "name" FROM "Team" WHERE "id" = ?').get(team.parent_id) as { name: string }).name : "";
    const members = db.prepare('SELECT u."username", m."role" FROM "TeamMember" m JOIN "User" u ON u."id" = m."user_id" WHERE m."team_id" = ? ORDER BY u."username"').all(team.id);
    const teams = (db.prepare('SELECT "name" FROM "Team" WHERE "org_id" = ? AND "id" <> ? ORDER BY "name"').all(org.id, team.id) as { name: string }[]).map(t => t.name);
    res.json({ org: { login: org.login, displayName: org.display_name }, team: { name: team.name, parent }, members, teams, canManage: canManageTeam(org.id, team, user) });
  });

  app.post("/api/orgs/:org/teams/:team/members", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const team = teamOf(org.id, String(req.params.team));
    if (!team) return bad(res, "Team not found", 404);
    const user = requireUser(db, req, res);
    if (!user) return;
    if (!canManageTeam(org.id, team, user)) return bad(res, "You cannot manage this team", 403);
    const target = userByLogin(db, String(req.body?.username ?? ""));
    if (!target) return bad(res, "Account not found", 404);
    if (db.prepare('SELECT 1 FROM "TeamMember" WHERE "team_id" = ? AND "user_id" = ?').get(team.id, target.id)) return bad(res, "Account is already a team member");
    db.prepare('INSERT INTO "TeamMember" ("team_id", "user_id", "role") VALUES (?, ?, \'member\')').run(team.id, target.id);
    res.status(201).json({ ok: true });
  });

  app.delete("/api/orgs/:org/teams/:team/members/:username", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const team = teamOf(org.id, String(req.params.team));
    if (!team) return bad(res, "Team not found", 404);
    const user = requireUser(db, req, res);
    if (!user) return;
    if (!canManageTeam(org.id, team, user)) return bad(res, "You cannot manage this team", 403);
    const target = userByLogin(db, String(req.params.username));
    if (target) db.prepare('DELETE FROM "TeamMember" WHERE "team_id" = ? AND "user_id" = ?').run(team.id, target.id);
    res.json({ ok: true });
  });

  app.put("/api/orgs/:org/teams/:team", (req, res) => {
    const org = loadOrg(req, res);
    if (!org) return;
    const team = teamOf(org.id, String(req.params.team));
    if (!team) return bad(res, "Team not found", 404);
    const user = requireUser(db, req, res);
    if (!user) return;
    if (!canManageTeam(org.id, team, user)) return bad(res, "You cannot manage this team", 403);
    const parentName = String(req.body?.parent ?? "");
    let parentId: number | null = null;
    if (parentName) {
      const parent = teamOf(org.id, parentName);
      if (!parent) return bad(res, "Parent team not found");
      // Walking up from the new parent must never reach this team.
      for (let cursor: TeamRow | undefined = parent; cursor; cursor = cursor.parent_id ? (db.prepare('SELECT * FROM "Team" WHERE "id" = ?').get(cursor.parent_id) as TeamRow) : undefined) {
        if (cursor.id === team.id) return bad(res, "Cyclic team hierarchy is not allowed");
      }
      parentId = parent.id;
    }
    db.prepare('UPDATE "Team" SET "parent_id" = ? WHERE "id" = ?').run(parentId, team.id);
    res.json({ ok: true });
  });

  // ------------------------------------------------------------ repositories

  const loadRepo = (req: Request, res: Response, min = 1) => {
    const repo = findRepo(db, String(req.params.owner), String(req.params.repo));
    const user = currentUser(db, req);
    if (!repo || repoLevel(db, repo, user) < 1) { bad(res, "Repository not found", 404); return null; }
    const level = repoLevel(db, repo, user);
    if (level < min) { bad(res, user ? "You do not have permission to perform this action" : "Sign in to continue", user ? 403 : 401); return null; }
    return { repo, user, level, data: repoData(repo) };
  };

  const createRepo = (owner: string, ownerType: string, name: string, description: string, visibility: string, data: RepoData, defaultBranch: string, forkOf: number | null) =>
    db.prepare('INSERT INTO "Repo" ("owner", "owner_type", "name", "description", "visibility", "default_branch", "fork_of", "updated_at", "data") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)')
      .run(owner, ownerType, name, description, visibility, defaultBranch, forkOf, now(), JSON.stringify(data));

  app.post("/api/repos", (req, res) => {
    const user = requireUser(db, req, res);
    if (!user) return;
    const name = String(req.body?.name ?? "").trim();
    const owner = String(req.body?.owner ?? "").trim() || user.username;
    if (!name) return bad(res, "Repository name is required");
    if (!/^[A-Za-z0-9._-]{1,100}$/.test(name) || name === "." || name === "..") return bad(res, "Repository name is invalid");
    let ownerType = "user";
    if (owner.toLowerCase() !== user.username.toLowerCase()) {
      const org = orgByLogin(db, owner);
      if (!org || orgRole(db, org.id, user) !== "owner") return bad(res, "You cannot create repositories for this owner", 403);
      ownerType = "org";
    }
    if (findRepo(db, owner, name)) return bad(res, "Repository name already exists on this account");
    const data: RepoData = { branches: { main: { files: {}, commits: [] } }, commits: {}, protections: [], labels: ["bug", "documentation", "enhancement"], milestones: ["v1.0"] };
    if (req.body?.readme) {
      const commit: Commit = { sha: sha(), message: "Initial commit", author: user.username, date: now(), changes: [{ path: "README.md", before: null, after: `${name}\n` }] };
      data.commits[commit.sha] = commit;
      data.branches.main = { files: { "README.md": `${name}\n` }, commits: [commit.sha] };
    }
    createRepo(ownerType === "org" ? orgByLogin(db, owner)!.login : user.username, ownerType, name, String(req.body?.description ?? "").trim(), req.body?.visibility === "private" ? "private" : "public", data, "main", null);
    res.status(201).json({ owner: ownerType === "org" ? orgByLogin(db, owner)!.login : user.username, name });
  });

  app.get("/api/repos/:owner/:repo", (req, res) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return;
    const { repo, data, level, user } = ctx;
    const branch = data.branches[String(req.query.branch ?? "")] ? String(req.query.branch) : repo.default_branch;
    const owners = user ? [user.username, ...(db.prepare('SELECT o."login" FROM "OrgMember" m JOIN "Org" o ON o."id" = m."org_id" WHERE m."user_id" = ? AND m."role" = \'owner\'').all(user.id) as { login: string }[]).map(o => o.login)] : [];
    res.json({
      repo: repoSummary(db, repo), level, defaultBranch: repo.default_branch, branch, branches: Object.keys(data.branches).sort(),
      files: data.branches[branch]?.files ?? {}, commitCount: data.branches[branch]?.commits.length ?? 0, protections: data.protections, owners,
      canAdmin: level >= 5, canWrite: level >= 3, signedIn: !!user,
    });
  });

  app.get("/api/repos/:owner/:repo/commits", (req, res) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return;
    const branch = ctx.data.branches[String(req.query.branch ?? "")] ? String(req.query.branch) : ctx.repo.default_branch;
    const commits = [...(ctx.data.branches[branch]?.commits ?? [])].reverse().map(s => ctx.data.commits[s]).map(c => ({ sha: c.sha, message: c.message, author: c.author, date: c.date }));
    res.json({ repo: repoSummary(db, ctx.repo), branch, commits });
  });

  app.get("/api/repos/:owner/:repo/commit/:sha", (req, res) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return;
    const commit = ctx.data.commits[String(req.params.sha)];
    if (!commit) return bad(res, "Commit not found", 404);
    res.json({ repo: repoSummary(db, ctx.repo), commit: { sha: commit.sha, message: commit.message, author: commit.author, date: commit.date }, files: commit.changes.map(c => fileDiff(c.path, c.before, c.after)) });
  });

  app.post("/api/repos/:owner/:repo/branches", (req, res) => {
    const ctx = loadRepo(req, res, 3);
    if (!ctx) return;
    const name = String(req.body?.name ?? "").trim();
    const from = String(req.body?.from ?? ctx.repo.default_branch);
    if (!validBranch(name)) return bad(res, "Invalid branch name");
    if (ctx.data.branches[name]) return bad(res, "Branch already exists");
    const source = ctx.data.branches[from];
    if (!source) return bad(res, "Source branch not found");
    ctx.data.branches[name] = { files: { ...source.files }, commits: [...source.commits] };
    saveRepo(db, ctx.repo, ctx.data);
    res.status(201).json({ name });
  });

  app.put("/api/repos/:owner/:repo/default-branch", (req, res) => {
    const ctx = loadRepo(req, res, 5);
    if (!ctx) return;
    const branch = String(req.body?.branch ?? "");
    if (!ctx.data.branches[branch]) return bad(res, "Branch not found");
    saveRepo(db, ctx.repo, ctx.data, { default_branch: branch });
    res.json({ ok: true });
  });

  app.put("/api/repos/:owner/:repo/visibility", (req, res) => {
    const ctx = loadRepo(req, res, 5);
    if (!ctx) return;
    const visibility = req.body?.visibility === "private" ? "private" : "public";
    saveRepo(db, ctx.repo, ctx.data, { visibility });
    res.json({ visibility });
  });

  app.post("/api/repos/:owner/:repo/files", (req, res) => {
    const ctx = loadRepo(req, res, 3);
    if (!ctx) return;
    const path = String(req.body?.path ?? "").trim();
    const message = String(req.body?.message ?? "").trim() || `Create ${path}`;
    const branchName = String(req.body?.branch ?? ctx.repo.default_branch);
    const branch = ctx.data.branches[branchName];
    if (!branch) return bad(res, "Branch not found");
    if (!path || path.startsWith("/") || path.endsWith("/") || path.split("/").some(p => p === "" || p === "." || p === "..") || /[\\:*?"<>|]/.test(path)) return bad(res, "Invalid file path");
    if (branch.files[path] !== undefined) return bad(res, "A file with this path already exists");
    const content = String(req.body?.content ?? "");
    const user = ctx.user!;
    const commit: Commit = { sha: sha(), message, author: user.username, date: now(), changes: [{ path, before: null, after: content }] };
    ctx.data.commits[commit.sha] = commit;
    branch.files[path] = content;
    branch.commits.push(commit.sha);
    saveRepo(db, ctx.repo, ctx.data);
    res.status(201).json({ path });
  });

  app.post("/api/repos/:owner/:repo/forks", (req, res) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return;
    if (!ctx.user) return bad(res, "Sign in to continue", 401);
    const name = String(req.body?.name ?? "").trim() || ctx.repo.name;
    if (!/^[A-Za-z0-9._-]{1,100}$/.test(name)) return bad(res, "Repository name is invalid");
    if (findRepo(db, ctx.user.username, name)) return bad(res, "Repository name already exists on this account");
    const visibility = ctx.repo.visibility === "private" ? "private" : (req.body?.visibility === "private" ? "private" : "public");
    const data: RepoData = { ...ctx.data, protections: [] };
    createRepo(ctx.user.username, "user", name, ctx.repo.description, visibility, data, ctx.repo.default_branch, ctx.repo.id);
    res.status(201).json({ owner: ctx.user.username, name });
  });

  app.get("/api/repos/:owner/:repo/access", (req, res) => {
    const ctx = loadRepo(req, res, 5);
    if (!ctx) return;
    const rows = db.prepare('SELECT "subject_type", "subject", "role" FROM "Access" WHERE "repo_id" = ? ORDER BY "subject_type", "subject"').all(ctx.repo.id) as { subject_type: string; subject: string; role: string }[];
    res.json({ repo: repoSummary(db, ctx.repo), grants: rows.map(r => ({ type: r.subject_type, subject: r.subject, role: r.role })) });
  });

  app.put("/api/repos/:owner/:repo/access", (req, res) => {
    const ctx = loadRepo(req, res, 5);
    if (!ctx) return;
    const type = req.body?.type === "team" ? "team" : "user";
    const subject = String(req.body?.subject ?? "").trim();
    const role = String(req.body?.role ?? "read").toLowerCase();
    if (rank(role) < 1) return bad(res, "Choose a role");
    if (type === "user" && !userByLogin(db, subject)) return bad(res, "Account not found", 404);
    if (type === "team") {
      const org = ctx.repo.owner_type === "org" ? orgByLogin(db, ctx.repo.owner) : undefined;
      if (!org || !teamOf(org.id, subject)) return bad(res, "Team not found", 404);
    }
    db.prepare('INSERT INTO "Access" ("repo_id", "subject_type", "subject", "role") VALUES (?, ?, ?, ?) ON CONFLICT ("repo_id", "subject_type", "subject") DO UPDATE SET "role" = excluded."role"').run(ctx.repo.id, type, subject, role);
    res.json({ ok: true });
  });

  app.post("/api/repos/:owner/:repo/protections", (req, res) => {
    const ctx = loadRepo(req, res, 5);
    if (!ctx) return;
    const pattern = String(req.body?.pattern ?? "").trim();
    if (!pattern) return bad(res, "Branch name pattern is required");
    const approvals = Math.max(0, Number(req.body?.approvals ?? 0) || 0);
    const checks = Array.isArray(req.body?.checks) ? req.body.checks.map(String) : [];
    ctx.data.protections = [...ctx.data.protections.filter(p => p.pattern !== pattern), { pattern, approvals, checks }];
    saveRepo(db, ctx.repo, ctx.data);
    res.status(201).json({ ok: true });
  });

  app.get("/api/repos/:owner/:repo/compare", (req, res) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return;
    const base = String(req.query.base ?? ctx.repo.default_branch), head = String(req.query.head ?? ctx.repo.default_branch);
    const result = compareBranches(ctx.data, base, head);
    if (!result) return bad(res, "Branch not found", 404);
    res.json({ repo: repoSummary(db, ctx.repo), branches: Object.keys(ctx.data.branches).sort(), base, head, ...result, canWrite: ctx.level >= 3 });
  });

  // ------------------------------------------------------------ issues and pull requests

  const issueOut = (row: IssueRow) => ({ number: row.number, kind: row.kind, title: row.title, state: row.state, author: row.author, createdAt: row.created_at, draft: !!(JSON.parse(row.data) as IssueData).draft });

  app.get("/api/repos/:owner/:repo/issues", (req, res) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return;
    const kind = req.query.kind === "pull" ? "pull" : "issue";
    const rows = db.prepare('SELECT * FROM "Issue" WHERE "repo_id" = ? AND "kind" = ? ORDER BY "number" DESC').all(ctx.repo.id, kind) as IssueRow[];
    res.json({ repo: repoSummary(db, ctx.repo), items: rows.map(issueOut), signedIn: !!ctx.user, canWrite: ctx.level >= 3 });
  });

  const nextNumber = (repoId: number) => ((db.prepare('SELECT MAX("number") AS n FROM "Issue" WHERE "repo_id" = ?').get(repoId) as { n: number | null }).n ?? 0) + 1;
  const insertIssue = (repoId: number, kind: string, title: string, body: string, author: string, data: IssueData) => {
    const number = nextNumber(repoId);
    db.prepare('INSERT INTO "Issue" ("repo_id", "number", "kind", "title", "body", "state", "author", "created_at", "data") VALUES (?, ?, ?, ?, ?, \'open\', ?, ?, ?)')
      .run(repoId, number, kind, title, body, author, now(), JSON.stringify(data));
    return number;
  };

  app.post("/api/repos/:owner/:repo/issues", (req, res) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return;
    if (!ctx.user) return bad(res, "Sign in to continue", 401);
    const title = String(req.body?.title ?? "").trim();
    if (!title) return bad(res, "Title is required");
    const number = insertIssue(ctx.repo.id, "issue", title, String(req.body?.body ?? "").trim(), ctx.user.username, { labels: [], milestone: "", assignees: [], timeline: [] });
    res.status(201).json({ number });
  });

  app.post("/api/repos/:owner/:repo/pulls", (req, res) => {
    const ctx = loadRepo(req, res, 3);
    if (!ctx) return;
    const title = String(req.body?.title ?? "").trim();
    const base = String(req.body?.base ?? ""), head = String(req.body?.head ?? "");
    if (!title) return bad(res, "Title is required");
    const result = compareBranches(ctx.data, base, head);
    if (!result) return bad(res, "Branch not found");
    if (result.identical) return bad(res, "These branches are identical; there is nothing to compare");
    const number = insertIssue(ctx.repo.id, "pull", title, String(req.body?.body ?? "").trim(), ctx.user!.username, {
      labels: [], milestone: "", assignees: [], timeline: [], base, head, draft: !!req.body?.draft, reviewers: [], pending: {}, checks: [],
    });
    res.status(201).json({ number });
  });

  const loadIssue = (req: Request, res: Response) => {
    const ctx = loadRepo(req, res);
    if (!ctx) return null;
    const row = db.prepare('SELECT * FROM "Issue" WHERE "repo_id" = ? AND "number" = ?').get(ctx.repo.id, Number(req.params.number)) as IssueRow | undefined;
    if (!row) { bad(res, "Not found", 404); return null; }
    const data = JSON.parse(row.data) as IssueData;
    const isAuthor = !!ctx.user && ctx.user.username.toLowerCase() === row.author.toLowerCase();
    return { ...ctx, row, issue: data, isAuthor };
  };
  const saveIssue = (row: IssueRow, data: IssueData, extra: Partial<IssueRow> = {}) => {
    const next = { ...row, ...extra };
    db.prepare('UPDATE "Issue" SET "title" = ?, "body" = ?, "state" = ?, "data" = ? WHERE "id" = ?').run(next.title, next.body, next.state, JSON.stringify(data), row.id);
  };
  const event = (data: IssueData, author: string, body: string) => data.timeline.push({ id: id(), type: "event", author, body, at: now() });

  /** Latest review per reviewer and the merge decision under the base branch's protection rule. */
  function mergeStatus(ctx: NonNullable<ReturnType<typeof loadIssue>>) {
    const { row, issue, data } = ctx;
    const latest = new Map<string, string>();
    for (const item of issue.timeline) if (item.type === "review" && item.state !== "commented") latest.set(item.author, item.state ?? "");
    const approvals = [...latest.entries()].filter(([who, s]) => s === "approved" && who !== row.author).length;
    const rule = data.protections.find(p => p.pattern === issue.base || (p.pattern.endsWith("*") && (issue.base ?? "").startsWith(p.pattern.slice(0, -1))));
    const checksOk = (rule?.checks ?? []).every(name => issue.checks?.find(c => c.name === name)?.status === "Success");
    const blocked = !!rule && (approvals < rule.approvals || !checksOk || [...latest.values()].includes("changes_requested"));
    return { approvals, blocked, rule: rule ?? null };
  }

  app.get("/api/repos/:owner/:repo/issues/:number", (req, res) => {
    const ctx = loadIssue(req, res);
    if (!ctx) return;
    const { row, issue, user, level, data, isAuthor } = ctx;
    let pull = null;
    if (row.kind === "pull") {
      const result = row.state === "merged" ? { commits: issue.mergedCommits ?? [], files: issue.merged ?? [] } : compareBranches(data, issue.base!, issue.head!) ?? { commits: [], files: [] };
      const status = mergeStatus(ctx);
      pull = {
        base: issue.base, head: issue.head, draft: !!issue.draft, reviewers: issue.reviewers ?? [], checks: issue.checks ?? [],
        pending: user ? issue.pending?.[user.username] ?? [] : [], commits: result.commits.map(c => ({ sha: c.sha, message: c.message, author: c.author, date: c.date })),
        files: result.files, blocked: status.blocked, canMerge: level >= 3 && row.state === "open" && !issue.draft && !status.blocked,
      };
    }
    res.json({
      repo: repoSummary(db, ctx.repo), number: row.number, kind: row.kind, title: row.title, body: row.body, state: row.state, author: row.author, createdAt: row.created_at,
      labels: issue.labels, milestone: issue.milestone, assignees: issue.assignees, timeline: issue.timeline, available: { labels: data.labels, milestones: data.milestones },
      pull, viewer: user?.username ?? null, canTriage: level >= 2 || isAuthor, canWrite: level >= 3, canAdmin: level >= 5, isAuthor,
    });
  });

  app.patch("/api/repos/:owner/:repo/issues/:number", (req, res) => {
    const ctx = loadIssue(req, res);
    if (!ctx) return;
    const { row, issue, user, level, isAuthor } = ctx;
    if (!user) return bad(res, "Sign in to continue", 401);
    const triage = level >= 2 || isAuthor;
    if (!triage) return bad(res, "You do not have permission to perform this action", 403);
    const body = req.body ?? {};
    const extra: Partial<IssueRow> = {};
    if (body.title !== undefined) {
      const title = String(body.title).trim();
      if (!title) return bad(res, "Title is required");
      extra.title = title;
    }
    if (body.body !== undefined) extra.body = String(body.body).trim();
    if (body.state !== undefined && row.state !== "merged") {
      const state = body.state === "closed" ? "closed" : "open";
      if (state !== row.state) {
        extra.state = state;
        const noun = row.kind === "pull" ? "pull request" : "issue";
        event(issue, user.username, state === "closed" ? `closed this ${noun}` : `reopened this ${noun}`);
      }
    }
    if (Array.isArray(body.labels)) issue.labels = body.labels.map(String);
    if (body.milestone !== undefined) issue.milestone = String(body.milestone);
    if (Array.isArray(body.assignees)) issue.assignees = body.assignees.map(String);
    if (Array.isArray(body.reviewers)) {
      const unknown = body.reviewers.find((r: string) => !userByLogin(db, String(r)));
      if (unknown) return bad(res, "Account not found", 404);
      issue.reviewers = body.reviewers.map(String);
    }
    if (body.draft === false && issue.draft) {
      issue.draft = false;
      event(issue, user.username, "marked this pull request as ready for review");
    }
    saveIssue(row, issue, extra);
    res.json({ ok: true });
  });

  app.post("/api/repos/:owner/:repo/issues/:number/comments", (req, res) => {
    const ctx = loadIssue(req, res);
    if (!ctx) return;
    if (!ctx.user) return bad(res, "Sign in to continue", 401);
    const body = String(req.body?.body ?? "").trim();
    if (!body) return bad(res, "Comment cannot be empty");
    ctx.issue.timeline.push({ id: id(), type: "comment", author: ctx.user.username, body, at: now() });
    saveIssue(ctx.row, ctx.issue);
    res.status(201).json({ ok: true });
  });

  app.post("/api/repos/:owner/:repo/issues/:number/pending", (req, res) => {
    const ctx = loadIssue(req, res);
    if (!ctx) return;
    if (!ctx.user) return bad(res, "Sign in to continue", 401);
    const body = String(req.body?.body ?? "").trim();
    if (!body) return bad(res, "Comment cannot be empty");
    const pending = ctx.issue.pending ?? {};
    pending[ctx.user.username] = [...(pending[ctx.user.username] ?? []), { path: String(req.body?.path ?? ""), line: Number(req.body?.line ?? 0), body }];
    ctx.issue.pending = pending;
    saveIssue(ctx.row, ctx.issue);
    res.status(201).json({ ok: true });
  });

  app.post("/api/repos/:owner/:repo/issues/:number/reviews", (req, res) => {
    const ctx = loadIssue(req, res);
    if (!ctx) return;
    if (!ctx.user) return bad(res, "Sign in to continue", 401);
    if (ctx.isAuthor && req.body?.state !== "commented") return bad(res, "Authors cannot approve or request changes on their own pull request");
    const state = ["approved", "changes_requested"].includes(req.body?.state) ? req.body.state : "commented";
    const body = String(req.body?.body ?? "").trim();
    if (state === "changes_requested" && !body) return bad(res, "A summary is required to request changes");
    const comments = ctx.issue.pending?.[ctx.user.username] ?? [];
    const text = [body, ...comments.map(c => `${c.path}:${c.line} ${c.body}`)].filter(Boolean).join("\n");
    ctx.issue.timeline.push({ id: id(), type: "review", author: ctx.user.username, body: text, at: now(), state });
    if (ctx.issue.pending) delete ctx.issue.pending[ctx.user.username];
    saveIssue(ctx.row, ctx.issue);
    res.status(201).json({ ok: true });
  });

  app.put("/api/repos/:owner/:repo/issues/:number/checks", (req, res) => {
    const ctx = loadIssue(req, res);
    if (!ctx) return;
    if (!ctx.user || ctx.level < 3) return bad(res, "You do not have permission to perform this action", 403);
    const name = String(req.body?.name ?? "test");
    const status = ["Pending", "Success", "Failure"].includes(req.body?.status) ? req.body.status : "Pending";
    const checks = (ctx.issue.checks ?? []).filter(c => c.name !== name);
    checks.push({ name, status, by: ctx.user.username });
    ctx.issue.checks = checks;
    saveIssue(ctx.row, ctx.issue);
    res.json({ ok: true });
  });

  app.post("/api/repos/:owner/:repo/issues/:number/merge", (req, res) => {
    const ctx = loadIssue(req, res);
    if (!ctx) return;
    const { row, issue, data, repo, user, level } = ctx;
    if (row.kind !== "pull" || !user || level < 3) return bad(res, "You do not have permission to perform this action", 403);
    if (row.state !== "open" || issue.draft) return bad(res, "This pull request cannot be merged");
    if (mergeStatus(ctx).blocked) return bad(res, "Merging is blocked by branch protection rules");
    const base = data.branches[issue.base!], head = data.branches[issue.head!];
    const result = compareBranches(data, issue.base!, issue.head!)!;
    issue.merged = compareTrees(base.files, head.files);
    issue.mergedCommits = result.commits;
    base.files = { ...head.files };
    for (const c of result.commits) if (!base.commits.includes(c.sha)) base.commits.push(c.sha);
    saveRepo(db, repo, data);
    saveIssue(row, issue, { state: "merged" });
    res.json({ ok: true });
  });
}
