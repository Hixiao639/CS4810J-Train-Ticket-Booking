import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { nextSeq, text } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const shelf = connection.prepare('SELECT "bootstrap" FROM "Shelf" WHERE "id" = ?').get(id) as { bootstrap: number } | undefined;
  if (!shelf) return { status: 404, body: { error: "Shelf not found" } };
  if (shelf.bootstrap) return { status: 403, body: { error: "The bootstrap shelf is immutable." } };
  const name = text(request.body.name).trim();
  if (!name) return { status: 422, body: { error: "The name field is required." } };
  connection.transaction(() => {
    connection.prepare('UPDATE "Shelf" SET "name" = ?, "description" = ?, "tags" = ?, "updated_seq" = ? WHERE "id" = ?')
      .run(name, text(request.body.description), text(request.body.tags), nextSeq(connection), id);
    if (Array.isArray(request.body.bookIds)) {
      connection.prepare('DELETE FROM "ShelfBook" WHERE "shelf_id" = ?').run(id);
      const add = connection.prepare('INSERT OR IGNORE INTO "ShelfBook" ("shelf_id", "book_id") SELECT ?, "id" FROM "Book" WHERE "id" = ?');
      for (const bookId of request.body.bookIds) add.run(id, Number(bookId));
    }
  })();
  return { status: 200, body: { shelf: { id, name } } };
}
