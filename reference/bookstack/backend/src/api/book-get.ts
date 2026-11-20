import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { isFavorite, recordView, visiblePages } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const book = connection.prepare('SELECT "id", "name", "description", "tags", "cover", "default_template" AS "defaultTemplate" FROM "Book" WHERE "id" = ?').get(id);
  if (!book) return { status: 404, body: { error: "Book not found" } };
  const user = currentUser(request, connection);
  if (request.query.record === "1") recordView(connection, user, "book", id);
  const shelves = connection.prepare('SELECT "Shelf"."id", "Shelf"."name" FROM "ShelfBook" JOIN "Shelf" ON "Shelf"."id" = "ShelfBook"."shelf_id" WHERE "ShelfBook"."book_id" = ? ORDER BY "Shelf"."id"').all(id);
  const chapters = connection.prepare('SELECT "id", "name" FROM "Chapter" WHERE "book_id" = ? ORDER BY "id"').all(id);
  return { status: 200, body: { book: { ...book as object, shelves, chapters, pages: visiblePages(connection, user, "book_id", id), favorite: isFavorite(connection, user, "book", id) } } };
}
