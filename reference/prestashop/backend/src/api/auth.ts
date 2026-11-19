import type Database from "better-sqlite3";
import { randomBytes, scryptSync, timingSafeEqual } from "node:crypto";
import type { ApiRequest } from "./types.js";

export const COOKIE = "ps_session";

export function hashPassword(password: string): string {
  const salt = randomBytes(16).toString("hex");
  return `${salt}:${scryptSync(password, salt, 32).toString("hex")}`;
}

export function verifyPassword(password: string, stored: string): boolean {
  const [salt, hash] = stored.split(":");
  if (!salt || !hash) return false;
  const actual = scryptSync(password, salt, 32);
  const expected = Buffer.from(hash, "hex");
  return expected.length === actual.length && timingSafeEqual(actual, expected);
}

function token(request: ApiRequest): string | undefined {
  const header = request.headers.cookie ?? "";
  for (const part of header.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === COOKIE) return decodeURIComponent(rest.join("="));
  }
}

export interface SessionUser { id: number; name: string; email: string }

export function currentUser(request: ApiRequest, connection: Database.Database): SessionUser | undefined {
  const value = token(request);
  if (!value) return undefined;
  return connection.prepare(`SELECT "Customer"."id", "Customer"."first_name" || ' ' || "Customer"."last_name" AS "name", "Customer"."email" FROM "Session" JOIN "Customer" ON "Customer"."id" = "Session"."user_id" WHERE "Session"."token" = ?`)
    .get(value) as SessionUser | undefined;
}

export function sessionToken(request: ApiRequest): string | undefined { return token(request); }
