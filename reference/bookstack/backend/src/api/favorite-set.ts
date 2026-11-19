import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { itemExists, nextSeq, TABLES, type ItemType } from "./content.js";

// PUT favorites the item for the current user; DELETE removes it (REQ-8.1).
export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const user = currentUser(request, connection);
  if (!user) return { status: 401, body: { error: "Log in to manage favorites." } };
  const type = request.params.type as ItemType;
  const id = Number(request.params.id);
  if (!(type in TABLES) || !itemExists(connection, type, id, user)) return { status: 404, body: { error: "Item not found" } };
  const favorite = request.body.favorite !== false;
  if (favorite) {
    connection.prepare('INSERT INTO "Favorite" ("user_id", "item_type", "item_id", "seq") VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING').run(user.id, type, id, nextSeq(connection));
  } else {
    connection.prepare('DELETE FROM "Favorite" WHERE "user_id" = ? AND "item_type" = ? AND "item_id" = ?').run(user.id, type, id);
  }
  return { status: 200, body: { favorite } };
}
