import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { COOKIE, sessionToken } from "./auth.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const token = sessionToken(request);
  if (token) connection.prepare('DELETE FROM "Session" WHERE "token" = ?').run(token);
  return { status: 200, body: { user: null }, headers: { "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0` } };
}
