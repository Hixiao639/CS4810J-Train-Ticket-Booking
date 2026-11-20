import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(_request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const books = connection.prepare('SELECT "id", "name", "description", "tags" FROM "Book" ORDER BY "name" COLLATE NOCASE').all();
  return { status: 200, body: { books } };
}
