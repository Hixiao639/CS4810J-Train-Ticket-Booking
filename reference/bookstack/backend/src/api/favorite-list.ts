import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { itemName, type ItemType } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const user = currentUser(request, connection);
  if (!user) return { status: 401, body: { error: "Log in to view favorites." } };
  const rows = connection.prepare('SELECT "item_type" AS "type", "item_id" AS "id" FROM "Favorite" WHERE "user_id" = ? ORDER BY "seq" DESC').all(user.id) as { type: ItemType; id: number }[];
  return { status: 200, body: { favorites: rows.map(row => ({ ...row, name: itemName(connection, row.type, row.id) })).filter(row => row.name !== undefined) } };
}
