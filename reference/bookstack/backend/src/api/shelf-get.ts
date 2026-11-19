import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { isFavorite, recordView } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const shelf = connection.prepare('SELECT "id", "name", "description", "tags", "bootstrap" FROM "Shelf" WHERE "id" = ?').get(id);
  if (!shelf) return { status: 404, body: { error: "Shelf not found" } };
  const user = currentUser(request, connection);
  if (request.query.record === "1") recordView(connection, user, "shelf", id);
  const books = connection.prepare('SELECT "Book"."id", "Book"."name" FROM "ShelfBook" JOIN "Book" ON "Book"."id" = "ShelfBook"."book_id" WHERE "ShelfBook"."shelf_id" = ? ORDER BY "Book"."name" COLLATE NOCASE').all(id);
  return { status: 200, body: { shelf: { ...shelf as object, books, favorite: isFavorite(connection, user, "shelf", id) } } };
}
