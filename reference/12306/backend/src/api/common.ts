import type Database from "better-sqlite3";
import { randomBytes } from "node:crypto";
import type { ApiRequest, ApiResponse } from "./types.js";
import { COOKIE, currentUser } from "./auth.js";

export type Handler = (request: ApiRequest, connection: Database.Database) => Promise<ApiResponse>;
export const ok = (body: unknown, status = 200): ApiResponse => ({ status, body });
export const fail = (status: number, error: string): ApiResponse => ({ status, body: { error } });
export const text = (value: unknown) => (typeof value === "string" ? value.trim() : "");
export const raw = (value: unknown) => (typeof value === "string" ? value : "");
export const viewer = (request: ApiRequest, connection: Database.Database) => currentUser(request, connection);
export const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
export const MOBILE = /^1\d{10}$/;
// The service day starts at 2026-07-21 (Asia/Shanghai); scenarios run within it.
export const TODAY = "2026-07-21";

export function startSession(connection: Database.Database, userId: number) {
  const token = randomBytes(24).toString("hex");
  connection.prepare('INSERT INTO "Session" ("token", "user_id") VALUES (?, ?)').run(token, userId);
  return { "Set-Cookie": `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax` };
}
