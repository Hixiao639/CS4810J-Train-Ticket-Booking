import type Database from "better-sqlite3";
import { randomBytes } from "node:crypto";
import type { ApiRequest, ApiResponse } from "./types.js";
import { COOKIE, verifyPassword } from "./auth.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const email = String(request.body.email ?? "").trim().toLowerCase();
  const password = String(request.body.password ?? "");
  const remember = request.body.remember === true;
  const user = connection.prepare('SELECT "id", "name", "email", "password_hash" FROM "User" WHERE lower("email") = ?').get(email) as
    { id: number; name: string; email: string; password_hash: string } | undefined;
  if (!user || !verifyPassword(password, user.password_hash)) return { status: 401, body: { error: "These credentials do not match our records." } };
  const token = randomBytes(24).toString("hex");
  connection.prepare('INSERT INTO "Session" ("token", "user_id", "remember") VALUES (?, ?, ?)').run(token, user.id, remember ? 1 : 0);
  const cookie = `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax${remember ? "; Max-Age=2592000" : ""}`;
  return { status: 200, body: { user: { id: user.id, name: user.name, email: user.email } }, headers: { "Set-Cookie": cookie } };
}
