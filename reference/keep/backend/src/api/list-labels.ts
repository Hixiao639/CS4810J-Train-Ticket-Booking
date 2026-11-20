import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(_request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const rows = connection.prepare('SELECT "id", "name", "is_default" FROM "Label" ORDER BY "is_default" DESC, "id"').all() as { id: number; name: string; is_default: number }[];
  return { status: 200, body: { labels: rows.map(row => ({ id: row.id, name: row.name, isDefault: row.is_default === 1 })) } };
}
