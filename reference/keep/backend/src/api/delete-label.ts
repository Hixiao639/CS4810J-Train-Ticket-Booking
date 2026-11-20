import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

// Membership rows cascade; the notes themselves are kept.
export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const label = connection.prepare('SELECT "is_default" FROM "Label" WHERE "id" = ?').get(id) as { is_default: number } | undefined;
  if (!label) return { status: 404, body: { error: "Label not found" } };
  if (label.is_default) return { status: 403, body: { error: "Reminders cannot be modified" } };
  connection.prepare('DELETE FROM "Label" WHERE "id" = ?').run(id);
  return { status: 200, body: { deleted: id } };
}
