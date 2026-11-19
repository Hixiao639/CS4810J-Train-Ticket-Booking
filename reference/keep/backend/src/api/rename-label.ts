import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const name = typeof request.body.name === "string" ? request.body.name.trim() : "";
  const label = connection.prepare('SELECT "is_default" FROM "Label" WHERE "id" = ?').get(id) as { is_default: number } | undefined;
  if (!label) return { status: 404, body: { error: "Label not found" } };
  if (label.is_default) return { status: 403, body: { error: "Reminders cannot be modified" } };
  if (!name) return { status: 400, body: { error: "Label name is required" } };
  const clash = connection.prepare('SELECT "id" FROM "Label" WHERE "name" = ?').get(name) as { id: number } | undefined;
  if (clash && clash.id !== id) return { status: 409, body: { error: "Label already exists" } };
  connection.prepare('UPDATE "Label" SET "name" = ? WHERE "id" = ?').run(name, id);
  return { status: 200, body: { label: { id, name, isDefault: false } } };
}
