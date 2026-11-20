import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const shelf = connection.prepare('SELECT "bootstrap" FROM "Shelf" WHERE "id" = ?').get(id) as { bootstrap: number } | undefined;
  if (!shelf) return { status: 404, body: { error: "Shelf not found" } };
  if (shelf.bootstrap) return { status: 403, body: { error: "The bootstrap shelf is immutable." } };
  connection.transaction(() => {
    connection.prepare('DELETE FROM "Shelf" WHERE "id" = ?').run(id);
    connection.prepare('DELETE FROM "Favorite" WHERE "item_type" = \'shelf\' AND "item_id" = ?').run(id);
    connection.prepare('DELETE FROM "View" WHERE "item_type" = \'shelf\' AND "item_id" = ?').run(id);
  })();
  return { status: 200, body: { deleted: id } };
}
