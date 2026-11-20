import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { nextSeq, text } from "./content.js";

// Publishes a page, or saves an owned draft when draft=true (REQ-6.1).
export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const bookId = Number(request.params.id);
  if (!connection.prepare('SELECT 1 FROM "Book" WHERE "id" = ?').get(bookId)) return { status: 404, body: { error: "Book not found" } };
  const title = text(request.body.title).trim();
  if (!title) return { status: 422, body: { error: "The name field is required." } };
  const draft = request.body.draft === true;
  const user = currentUser(request, connection);
  if (draft && !user) return { status: 401, body: { error: "Log in to save drafts." } };
  const chapterId = request.body.chapterId == null || request.body.chapterId === "" ? null : Number(request.body.chapterId);
  if (chapterId !== null && !connection.prepare('SELECT 1 FROM "Chapter" WHERE "id" = ? AND "book_id" = ?').get(chapterId, bookId)) return { status: 422, body: { error: "Chapter does not belong to this book." } };
  const result = connection.prepare('INSERT INTO "Page" ("book_id", "chapter_id", "title", "body", "draft", "owner_id", "updated_seq") VALUES (?, ?, ?, ?, ?, ?, ?)')
    .run(bookId, chapterId, title, text(request.body.body), draft ? 1 : 0, user?.id ?? null, nextSeq(connection));
  return { status: 201, body: { page: { id: Number(result.lastInsertRowid), title, bookId, chapterId, draft } } };
}
