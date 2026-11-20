import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(_request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const shelves = connection.prepare('SELECT "id", "name", "description", "tags", "bootstrap" FROM "Shelf" ORDER BY "bootstrap" DESC, "name" COLLATE NOCASE').all();
  return { status: 200, body: { shelves } };
}
