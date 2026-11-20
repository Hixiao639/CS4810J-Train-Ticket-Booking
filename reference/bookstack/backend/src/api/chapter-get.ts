import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { isFavorite, recordView, visiblePages } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const chapter = connection.prepare('SELECT "Chapter"."id", "Chapter"."name", "Chapter"."description", "Chapter"."book_id" AS "bookId", "Book"."name" AS "bookName" FROM "Chapter" JOIN "Book" ON "Book"."id" = "Chapter"."book_id" WHERE "Chapter"."id" = ?').get(id);
  if (!chapter) return { status: 404, body: { error: "Chapter not found" } };
  const user = currentUser(request, connection);
  if (request.query.record === "1") recordView(connection, user, "chapter", id);
  return { status: 200, body: { chapter: { ...chapter as object, pages: visiblePages(connection, user, "chapter_id", id), favorite: isFavorite(connection, user, "chapter", id) } } };
}
