import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { readNote, writeLabels } from "./note-records.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const { title, content, pinned, color, labels } = request.body;
  if (typeof title !== "string" || typeof content !== "string") return { status: 400, body: { error: "Title and content are required" } };
  if (!title.trim() && !content.trim()) return { status: 400, body: { error: "Empty note" } };
  const id = connection.transaction(() => {
    const result = connection.prepare('INSERT INTO "Note" ("title", "content", "pinned", "color") VALUES (?, ?, ?, ?)')
      .run(title, content, pinned === true ? 1 : 0, typeof color === "string" && color ? color : "Default");
    const noteId = Number(result.lastInsertRowid);
    writeLabels(connection, noteId, labels);
    return noteId;
  })();
  return { status: 201, body: { note: readNote(connection, id) } };
}
