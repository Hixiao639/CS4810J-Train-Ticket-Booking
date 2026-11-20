import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  return { status: 200, body: { user: currentUser(request, connection) ?? null } };
}
