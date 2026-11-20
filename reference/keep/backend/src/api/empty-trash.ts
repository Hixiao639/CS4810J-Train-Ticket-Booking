import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(_request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const result = connection.prepare('DELETE FROM "Note" WHERE "state" = \'trashed\'').run();
  return { status: 200, body: { removed: result.changes } };
}
