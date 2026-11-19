import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const name = typeof request.body.name === "string" ? request.body.name.trim() : "";
  if (!name) return { status: 400, body: { error: "Label name is required" } };
  if (connection.prepare('SELECT 1 FROM "Label" WHERE "name" = ?').get(name)) return { status: 409, body: { error: "Label already exists" } };
  const result = connection.prepare('INSERT INTO "Label" ("name") VALUES (?)').run(name);
  return { status: 201, body: { label: { id: Number(result.lastInsertRowid), name, isDefault: false } } };
}
