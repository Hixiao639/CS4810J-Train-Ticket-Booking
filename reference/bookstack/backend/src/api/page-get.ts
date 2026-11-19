import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { isFavorite, itemExists, recordView } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const user = currentUser(request, connection);
  if (!itemExists(connection, "page", id, user)) return { status: 404, body: { error: "Page not found" } };
  const page = connection.prepare(`SELECT "Page"."id", "Page"."title", "Page"."body", "Page"."draft", "Page"."book_id" AS "bookId", "Book"."name" AS "bookName",
    "Page"."chapter_id" AS "chapterId", "Chapter"."name" AS "chapterName" FROM "Page" JOIN "Book" ON "Book"."id" = "Page"."book_id"
    LEFT JOIN "Chapter" ON "Chapter"."id" = "Page"."chapter_id" WHERE "Page"."id" = ?`).get(id) as { draft: number };
  if (request.query.record === "1" && !page.draft) recordView(connection, user, "page", id);
  return { status: 200, body: { page: { ...page, draft: page.draft === 1, favorite: isFavorite(connection, user, "page", id) } } };
}
