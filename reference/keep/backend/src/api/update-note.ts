import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { readNote, writeLabels } from "./note-records.js";

const STATES = new Set(["active", "archived", "trashed"]);

// Partial update: content edits, pin, color, label set and lifecycle state (archive, trash, restore).
export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  if (!readNote(connection, id)) return { status: 404, body: { error: "Note not found" } };
  const { title, content, pinned, color, state, labels } = request.body;
  if (state !== undefined && !STATES.has(String(state))) return { status: 400, body: { error: "Invalid state" } };
  connection.transaction(() => {
    const set = (column: string, value: unknown) =>
      connection.prepare(`UPDATE "Note" SET "${column}" = ?, "updated_at" = strftime('%Y-%m-%dT%H:%M:%fZ', 'now') WHERE "id" = ?`).run(value, id);
    if (typeof title === "string") set("title", title);
    if (typeof content === "string") set("content", content);
    if (typeof pinned === "boolean") set("pinned", pinned ? 1 : 0);
    if (typeof color === "string" && color) set("color", color);
    if (typeof state === "string") set("state", state);
    writeLabels(connection, id, labels);
  })();
  return { status: 200, body: { note: readNote(connection, id) } };
}
