import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { nextSeq, text } from "./content.js";

export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  if (!connection.prepare('SELECT 1 FROM "Book" WHERE "id" = ?').get(id)) return { status: 404, body: { error: "Book not found" } };
  const name = text(request.body.name).trim();
  if (!name) return { status: 422, body: { error: "The name field is required." } };
  connection.prepare('UPDATE "Book" SET "name" = ?, "description" = ?, "tags" = ?, "cover" = COALESCE(?, "cover"), "default_template" = COALESCE(?, "default_template"), "updated_seq" = ? WHERE "id" = ?')
    .run(name, text(request.body.description), text(request.body.tags), text(request.body.cover) || null, text(request.body.defaultTemplate) || null, nextSeq(connection), id);
  return { status: 200, body: { book: { id, name } } };
}
