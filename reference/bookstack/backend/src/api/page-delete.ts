import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { itemExists } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const user = currentUser(request, connection);
  if (!itemExists(connection, "page", id, user)) return { status: 404, body: { error: "Page not found" } };
  const page = connection.prepare('SELECT "book_id" AS "bookId" FROM "Page" WHERE "id" = ?').get(id) as { bookId: number };
  connection.transaction(() => {
    connection.prepare('DELETE FROM "Page" WHERE "id" = ?').run(id);
    connection.prepare('DELETE FROM "Favorite" WHERE "item_type" = \'page\' AND "item_id" = ?').run(id);
    connection.prepare('DELETE FROM "View" WHERE "item_type" = \'page\' AND "item_id" = ?').run(id);
  })();
  return { status: 200, body: { deleted: id, bookId: page.bookId } };
}
