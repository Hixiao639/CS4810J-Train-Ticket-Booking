// Shared backend helpers: sessions, permissions, repository content and diffs.
import type { Request, Response } from "express";
import type Database from "better-sqlite3";
import { randomBytes, scryptSync, timingSafeEqual } from "node:crypto";

export type Db = Database.Database;
export type User = { id: number; username: string; email: string };
export type Commit = { sha: string; message: string; author: string; date: string; changes: { path: string; before: string | null; after: string | null }[] };
export type Branch = { files: Record<string, string>; commits: string[] };
export type Protection = { pattern: string; approvals: number; checks: string[] };
export type RepoData = { branches: Record<string, Branch>; commits: Record<string, Commit>; protections: Protection[]; labels: string[]; milestones: string[] };
export type RepoRow = { id: number; owner: string; owner_type: string; name: string; description: string; visibility: string; default_branch: string; fork_of: number | null; updated_at: string; data: string };
export type Item = { id: string; type: "comment" | "event" | "review"; author: string; body: string; at: string; state?: string };
export type PendingComment = { path: string; line: number; body: string };
export type IssueData = {
  labels: string[]; milestone: string; assignees: string[]; timeline: Item[];
  base?: string; head?: string; draft?: boolean; reviewers?: string[]; pending?: Record<string, PendingComment[]>;
  checks?: { name: string; status: string; by: string }[]; merged?: FileDiff[]; mergedCommits?: Commit[];
};
export type IssueRow = { id: number; repo_id: number; number: number; kind: string; title: string; body: string; state: string; author: string; created_at: string; data: string };
export type DiffLine = { type: "add" | "del" | "ctx"; text: string; oldNo: number | null; newNo: number | null };
export type FileDiff = { path: string; additions: number; deletions: number; lines: DiffLine[] };

export const ROLES = ["read", "triage", "write", "maintain", "admin"] as const;
export const rank = (role: string) => ROLES.indexOf(role.toLowerCase() as (typeof ROLES)[number]) + 1;
export const now = () => new Date().toISOString();
export const sha = () => randomBytes(20).toString("hex");
export const id = () => randomBytes(6).toString("hex");

export function hashPassword(password: string): string {
  const salt = randomBytes(16).toString("hex");
  return `${salt}:${scryptSync(password, salt, 32).toString("hex")}`;
}
export function checkPassword(password: string, stored: string): boolean {
  const [salt, hash] = stored.split(":");
  const candidate = scryptSync(password, salt, 32);
  const expected = Buffer.from(hash, "hex");
  return candidate.length === expected.length && timingSafeEqual(candidate, expected);
}

export function readToken(req: Request): string | null {
  for (const part of (req.headers.cookie ?? "").split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === "session") return decodeURIComponent(v.join("="));
  }
  return null;
}
export function currentUser(db: Db, req: Request): User | null {
  const token = readToken(req);
  if (!token) return null;
  return (db.prepare('SELECT u."id", u."username", u."email" FROM "Session" s JOIN "User" u ON u."id" = s."user_id" WHERE s."token" = ?').get(token) as User | undefined) ?? null;
}
export function requireUser(db: Db, req: Request, res: Response): User | null {
  const user = currentUser(db, req);
  if (!user) res.status(401).json({ error: "Sign in to continue" });
  return user;
}
export function userByLogin(db: Db, login: string): (User & { password: string }) | undefined {
  const value = login.trim().toLowerCase();
  return db.prepare('SELECT * FROM "User" WHERE lower("username") = ? OR lower("email") = ?').get(value, value) as (User & { password: string }) | undefined;
}

// ---------------------------------------------------------------- organizations and permissions

export type OrgRow = { id: number; login: string; display_name: string };
export const orgByLogin = (db: Db, login: string) => db.prepare('SELECT * FROM "Org" WHERE lower("login") = lower(?)').get(login) as OrgRow | undefined;
export function orgRole(db: Db, orgId: number, user: User | null): string | null {
  if (!user) return null;
  const row = db.prepare('SELECT "role" FROM "OrgMember" WHERE "org_id" = ? AND "user_id" = ?').get(orgId, user.id) as { role: string } | undefined;
  return row?.role ?? null;
}

/** Repository permission level 0 (none) … 5 (admin) for a viewer. */
export function repoLevel(db: Db, repo: RepoRow, user: User | null): number {
  let level = repo.visibility === "public" ? 1 : 0;
  if (!user) return level;
  if (repo.owner_type === "user" && repo.owner.toLowerCase() === user.username.toLowerCase()) return 5;
  if (repo.owner_type === "org") {
    const org = orgByLogin(db, repo.owner);
    if (org && orgRole(db, org.id, user) === "owner") return 5;
    if (org) {
      const teams = db.prepare('SELECT t."name" FROM "TeamMember" m JOIN "Team" t ON t."id" = m."team_id" WHERE m."user_id" = ? AND t."org_id" = ?').all(user.id, org.id) as { name: string }[];
      for (const t of teams) {
        const grant = db.prepare('SELECT "role" FROM "Access" WHERE "repo_id" = ? AND "subject_type" = \'team\' AND "subject" = ?').get(repo.id, t.name) as { role: string } | undefined;
        if (grant) level = Math.max(level, rank(grant.role));
      }
    }
  }
  const direct = db.prepare('SELECT "role" FROM "Access" WHERE "repo_id" = ? AND "subject_type" = \'user\' AND lower("subject") = lower(?)').get(repo.id, user.username) as { role: string } | undefined;
  if (direct) level = Math.max(level, rank(direct.role));
  return level;
}

export const repoData = (repo: RepoRow) => JSON.parse(repo.data) as RepoData;
export function findRepo(db: Db, owner: string, name: string): RepoRow | undefined {
  return db.prepare('SELECT * FROM "Repo" WHERE lower("owner") = lower(?) AND lower("name") = lower(?)').get(owner, name) as RepoRow | undefined;
}
export function saveRepo(db: Db, repo: RepoRow, data: RepoData, extra: Partial<RepoRow> = {}) {
  const next = { ...repo, ...extra, data: JSON.stringify(data), updated_at: now() };
  db.prepare('UPDATE "Repo" SET "description" = ?, "visibility" = ?, "default_branch" = ?, "updated_at" = ?, "data" = ? WHERE "id" = ?')
    .run(next.description, next.visibility, next.default_branch, next.updated_at, next.data, repo.id);
  return next;
}

export function repoSummary(db: Db, repo: RepoRow) {
  const fork = repo.fork_of ? (db.prepare('SELECT "owner", "name" FROM "Repo" WHERE "id" = ?').get(repo.fork_of) as { owner: string; name: string } | undefined) : undefined;
  return { owner: repo.owner, name: repo.name, fullName: `${repo.owner}/${repo.name}`, description: repo.description, visibility: repo.visibility, updatedAt: repo.updated_at, forkOf: fork ? `${fork.owner}/${fork.name}` : null };
}

/** Repositories a viewer may read, newest first. */
export function visibleRepos(db: Db, user: User | null): RepoRow[] {
  const all = db.prepare('SELECT * FROM "Repo" ORDER BY "id"').all() as RepoRow[];
  return all.filter(r => repoLevel(db, r, user) >= 1);
}

// ---------------------------------------------------------------- diffs

export function diffText(before: string, after: string): DiffLine[] {
  const a = before === "" ? [] : before.replace(/\n$/, "").split("\n");
  const b = after === "" ? [] : after.replace(/\n$/, "").split("\n");
  const n = a.length, m = b.length;
  const lcs: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) lcs[i][j] = a[i] === b[j] ? lcs[i + 1][j + 1] + 1 : Math.max(lcs[i + 1][j], lcs[i][j + 1]);
  const out: DiffLine[] = [];
  let i = 0, j = 0;
  while (i < n || j < m) {
    if (i < n && j < m && a[i] === b[j]) { out.push({ type: "ctx", text: a[i], oldNo: i + 1, newNo: j + 1 }); i++; j++; }
    else if (j < m && (i >= n || lcs[i][j + 1] >= lcs[i + 1][j])) { out.push({ type: "add", text: b[j], oldNo: null, newNo: j + 1 }); j++; }
    else { out.push({ type: "del", text: a[i], oldNo: i + 1, newNo: null }); i++; }
  }
  return out;
}

export function fileDiff(path: string, before: string | null, after: string | null): FileDiff {
  const lines = diffText(before ?? "", after ?? "");
  return { path, additions: lines.filter(l => l.type === "add").length, deletions: lines.filter(l => l.type === "del").length, lines };
}

export function compareTrees(base: Record<string, string>, head: Record<string, string>): FileDiff[] {
  const paths = [...new Set([...Object.keys(base), ...Object.keys(head)])].sort();
  return paths.filter(p => base[p] !== head[p]).map(p => fileDiff(p, base[p] ?? null, head[p] ?? null));
}

export function compareBranches(data: RepoData, base: string, head: string) {
  const b = data.branches[base], h = data.branches[head];
  if (!b || !h) return null;
  const baseCommits = new Set(b.commits);
  const commits = h.commits.filter(c => !baseCommits.has(c)).map(c => data.commits[c]);
  const files = compareTrees(b.files, h.files);
  return { commits, files, identical: files.length === 0 && commits.length === 0 };
}

export const validName = (name: string) => /^[a-z0-9]([a-z0-9-]{0,37}[a-z0-9])?$/.test(name) && !name.includes("--");
export const validBranch = (name: string) => /^[A-Za-z0-9._/-]+$/.test(name) && !name.includes("..") && !name.startsWith("/") && !name.endsWith("/") && !name.startsWith("-") && !name.endsWith(".lock") && !name.endsWith(".");
