import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";
import { itemExists, nextSeq, text } from "./content.js";

// Saving a draft with draft=false publishes it.
export async function handle(request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  const id = Number(request.params.id);
  const user = currentUser(request, connection);
  if (!itemExists(connection, "page", id, user)) return { status: 404, body: { error: "Page not found" } };
  const title = text(request.body.title).trim();
  if (!title) return { status: 422, body: { error: "The name field is required." } };
  const current = connection.prepare('SELECT "draft" FROM "Page" WHERE "id" = ?').get(id) as { draft: number };
  const draft = request.body.draft === true ? 1 : request.body.draft === false ? 0 : current.draft;
  connection.prepare('UPDATE "Page" SET "title" = ?, "body" = ?, "draft" = ?, "updated_seq" = ? WHERE "id" = ?')
    .run(title, text(request.body.body), draft, nextSeq(connection), id);
  return { status: 200, body: { page: { id, title, draft: draft === 1 } } };
}
