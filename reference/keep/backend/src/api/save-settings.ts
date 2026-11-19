import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { readSettings } from "./get-settings.js";

const KEYS = ["addNewItemsToBottom", "moveCheckedItemsToBottom"];

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const update = connection.prepare('INSERT INTO "Setting" ("key", "value") VALUES (?, ?) ON CONFLICT ("key") DO UPDATE SET "value" = excluded."value"');
  connection.transaction(() => {
    for (const key of KEYS) if (typeof request.body[key] === "boolean") update.run(key, request.body[key] ? 1 : 0);
  })();
  return { status: 200, body: { settings: readSettings(connection) } };
}
