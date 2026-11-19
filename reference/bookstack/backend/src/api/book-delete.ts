import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  if (!connection.prepare('SELECT 1 FROM "Book" WHERE "id" = ?').get(id)) return { status: 404, body: { error: "Book not found" } };
  connection.transaction(() => {
    const pages = connection.prepare('SELECT "id" FROM "Page" WHERE "book_id" = ?').all(id) as { id: number }[];
    const chapters = connection.prepare('SELECT "id" FROM "Chapter" WHERE "book_id" = ?').all(id) as { id: number }[];
    const forget = (type: string, itemId: number) => {
      connection.prepare('DELETE FROM "Favorite" WHERE "item_type" = ? AND "item_id" = ?').run(type, itemId);
      connection.prepare('DELETE FROM "View" WHERE "item_type" = ? AND "item_id" = ?').run(type, itemId);
    };
    pages.forEach(page => forget("page", page.id));
    chapters.forEach(chapter => forget("chapter", chapter.id));
    forget("book", id);
    connection.prepare('DELETE FROM "Book" WHERE "id" = ?').run(id);
  })();
  return { status: 200, body: { deleted: id } };
}
