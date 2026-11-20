import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { nextSeq, text } from "./content.js";

// A shelfId places the new book in that shelf (REQ-5.6).
export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const name = text(request.body.name).trim();
  if (!name) return { status: 422, body: { error: "The name field is required." } };
  const shelfId = request.body.shelfId == null || request.body.shelfId === "" ? undefined : Number(request.body.shelfId);
  if (shelfId !== undefined && !connection.prepare('SELECT 1 FROM "Shelf" WHERE "id" = ?').get(shelfId)) return { status: 404, body: { error: "Shelf not found" } };
  const id = connection.transaction(() => {
    const result = connection.prepare('INSERT INTO "Book" ("name", "description", "tags", "cover", "default_template", "updated_seq") VALUES (?, ?, ?, ?, ?, ?)')
      .run(name, text(request.body.description), text(request.body.tags), text(request.body.cover) || null, text(request.body.defaultTemplate) || null, nextSeq(connection));
    const bookId = Number(result.lastInsertRowid);
    if (shelfId !== undefined) connection.prepare('INSERT INTO "ShelfBook" ("shelf_id", "book_id") VALUES (?, ?)').run(shelfId, bookId);
    return bookId;
  })();
  return { status: 201, body: { book: { id, name } } };
}
