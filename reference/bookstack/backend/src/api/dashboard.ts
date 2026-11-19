import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { itemName, type ItemType } from "./content.js";

type Ref = { type: ItemType; id: number };
const named = (connection: Database.Database, refs: Ref[]) =>
  refs.map(ref => ({ ...ref, name: itemName(connection, ref.type, ref.id) })).filter(ref => ref.name !== undefined);

// Homepage lists: drafts, recently viewed (10), most viewed favorites (4), recently updated pages (5).
export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const user = currentUser(request, connection);
  const recentPages = connection.prepare('SELECT \'page\' AS "type", "id", "title" AS "name" FROM "Page" WHERE "draft" = 0 ORDER BY "updated_seq" DESC LIMIT 5').all();
  if (!user) return { status: 200, body: { user: null, recentPages } };
  const drafts = connection.prepare('SELECT \'page\' AS "type", "id", "title" AS "name" FROM "Page" WHERE "draft" = 1 AND "owner_id" = ? ORDER BY "updated_seq" DESC LIMIT 6').all(user.id);
  const viewed = named(connection, connection.prepare('SELECT "item_type" AS "type", "item_id" AS "id" FROM "View" WHERE "user_id" = ? ORDER BY "last_seq" DESC LIMIT 10').all(user.id) as Ref[]);
  const favorites = named(connection, connection.prepare(`SELECT "Favorite"."item_type" AS "type", "Favorite"."item_id" AS "id" FROM "Favorite"
    LEFT JOIN "View" ON "View"."user_id" = "Favorite"."user_id" AND "View"."item_type" = "Favorite"."item_type" AND "View"."item_id" = "Favorite"."item_id"
    WHERE "Favorite"."user_id" = ? ORDER BY COALESCE("View"."count", 0) DESC, "Favorite"."seq" DESC LIMIT 4`).all(user.id) as Ref[]);
  return { status: 200, body: { user, drafts, viewed, favorites, recentPages } };
}
