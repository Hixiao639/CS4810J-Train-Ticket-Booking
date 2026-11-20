import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export function readSettings(connection: Database.Database): Record<string, boolean> {
  const rows = connection.prepare('SELECT "key", "value" FROM "Setting"').all() as { key: string; value: number }[];
  return Object.fromEntries(rows.map(row => [row.key, row.value === 1]));
}

export async function handle(_request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  return { status: 200, body: { settings: readSettings(connection) } };
}
