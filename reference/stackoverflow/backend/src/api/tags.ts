import { fail, ok, parseTags, text, viewer, type Handler } from "./common.js";

export const list: Handler = async (_request, connection) =>
  ok({ tags: connection.prepare('SELECT "name", "description", "question_count" AS "count", "related" FROM "Tag" ORDER BY "question_count" DESC, "name"').all(), hasNext: false });

export const get: Handler = async (request, connection) => {
  const tag = connection.prepare('SELECT "name", "description", "question_count" AS "count", "related" FROM "Tag" WHERE "name" = ?').get(text(request.params.name)) as { name: string; related: string } | undefined;
  if (!tag) return fail(404, "Tag not found");
  const user = viewer(request, connection);
  const watched = user ? !!connection.prepare('SELECT 1 FROM "Watch" WHERE "user_id" = ? AND "tag" = ?').get(user.id, tag.name) : false;
  return ok({ tag: { ...tag, related: tag.related.split(",").filter(Boolean), watched } });
};

export const watch: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in to watch tags.");
  const name = text(request.params.name);
  if (request.body.watch === false) connection.prepare('DELETE FROM "Watch" WHERE "user_id" = ? AND "tag" = ?').run(user.id, name);
  else connection.prepare('INSERT OR IGNORE INTO "Watch" ("user_id", "tag") VALUES (?, ?)').run(user.id, name);
  return ok({ watched: request.body.watch !== false });
};

// Typing a tag suggests matching tags plus their related tags (node.js -> node.js, http, retry).
export const suggest: Handler = async (request, connection) => {
  const term = parseTags(request.query.q).pop() ?? "";
  if (!term) return ok({ suggestions: [] });
  const matches = connection.prepare('SELECT "name", "related" FROM "Tag" WHERE "name" LIKE ? ORDER BY "question_count" DESC LIMIT 5').all(`${term}%`) as { name: string; related: string }[];
  const names = [...new Set(matches.flatMap(tag => [tag.name, ...(tag.name === term ? tag.related.split(",").filter(Boolean) : [])]))];
  return ok({ suggestions: names.slice(0, 6) });
};

export const sidebar: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return ok({ watched: [], filters: [] });
  return ok({
    watched: (connection.prepare('SELECT "tag" FROM "Watch" WHERE "user_id" = ? ORDER BY "tag"').all(user.id) as { tag: string }[]).map(row => row.tag),
    filters: connection.prepare('SELECT "id", "title", "unanswered", "sort", "tags" FROM "Filter" WHERE "user_id" = ? ORDER BY "id"').all(user.id),
  });
};

export const saveFilter: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in to save filters.");
  const title = text(request.body.title).trim();
  if (!title) return fail(422, "Filter title is required");
  const id = Number(connection.prepare('INSERT INTO "Filter" ("user_id", "title", "unanswered", "sort", "tags") VALUES (?, ?, ?, ?, ?)')
    .run(user.id, title, request.body.unanswered === true ? 1 : 0, text(request.body.sort) || "newest", parseTags(request.body.tags).join(",")).lastInsertRowid);
  return ok({ filter: { id } }, 201);
};
