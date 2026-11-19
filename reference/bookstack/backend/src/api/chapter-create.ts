import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { nextSeq, text } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const bookId = Number(request.params.id);
  if (!connection.prepare('SELECT 1 FROM "Book" WHERE "id" = ?').get(bookId)) return { status: 404, body: { error: "Book not found" } };
  const name = text(request.body.name).trim();
  if (!name) return { status: 422, body: { error: "The name field is required." } };
  const result = connection.prepare('INSERT INTO "Chapter" ("book_id", "name", "description", "updated_seq") VALUES (?, ?, ?, ?)')
    .run(bookId, name, text(request.body.description), nextSeq(connection));
  return { status: 201, body: { chapter: { id: Number(result.lastInsertRowid), name, bookId } } };
}
