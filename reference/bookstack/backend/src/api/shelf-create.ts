import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { nextSeq, text } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const name = text(request.body.name).trim();
  if (!name) return { status: 422, body: { error: "The name field is required." } };
  const result = connection.prepare('INSERT INTO "Shelf" ("name", "description", "tags", "updated_seq") VALUES (?, ?, ?, ?)')
    .run(name, text(request.body.description), text(request.body.tags), nextSeq(connection));
  const id = Number(result.lastInsertRowid);
  if (Array.isArray(request.body.bookIds)) {
    const add = connection.prepare('INSERT OR IGNORE INTO "ShelfBook" ("shelf_id", "book_id") SELECT ?, "id" FROM "Book" WHERE "id" = ?');
    for (const bookId of request.body.bookIds) add.run(id, Number(bookId));
  }
  return { status: 201, body: { shelf: { id, name } } };
}
