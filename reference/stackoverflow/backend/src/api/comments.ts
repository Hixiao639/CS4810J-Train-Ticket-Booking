import { fail, ok, text, viewer, type Handler } from "./common.js";
import { now } from "../db/clock.js";

const EDIT_WINDOW = 5 * 60 * 1000;
type Row = { id: number; author_id: number; created_at: string; post_type: string; post_id: number };

export const create: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in to comment.");
  const type = text(request.body.postType), postId = Number(request.body.postId), body = text(request.body.body).trim();
  const parentId = request.body.parentId == null ? null : Number(request.body.parentId);
  if (!body) return fail(422, "Comment cannot be empty");
  if (parentId !== null) {
    const parent = connection.prepare('SELECT "post_type", "post_id" FROM "Comment" WHERE "id" = ?').get(parentId) as { post_type: string; post_id: number } | undefined;
    if (!parent) return fail(404, "Comment not found");
    const id = Number(connection.prepare('INSERT INTO "Comment" ("post_type", "post_id", "parent_id", "author_id", "body", "created_at") VALUES (?, ?, ?, ?, ?, ?)').run(parent.post_type, parent.post_id, parentId, user.id, body, now()).lastInsertRowid);
    return ok({ comment: { id } }, 201);
  }
  const table = type === "question" ? "Question" : type === "answer" ? "Answer" : "";
  if (!table || !connection.prepare(`SELECT 1 FROM "${table}" WHERE "id" = ? AND "deleted" = 0`).get(postId)) return fail(404, "Post not found");
  const id = Number(connection.prepare('INSERT INTO "Comment" ("post_type", "post_id", "author_id", "body", "created_at") VALUES (?, ?, ?, ?, ?)').run(type, postId, user.id, body, now()).lastInsertRowid);
  return ok({ comment: { id } }, 201);
};

export const update: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const comment = connection.prepare('SELECT * FROM "Comment" WHERE "id" = ?').get(Number(request.params.id)) as Row | undefined;
  if (!comment) return fail(404, "Comment not found");
  if (!user || user.id !== comment.author_id) return fail(403, "Only the author can edit this comment.");
  if (Date.parse(now()) - Date.parse(comment.created_at) >= EDIT_WINDOW) return fail(403, "Comments can only be edited for 5 minutes.");
  const body = text(request.body.body).trim();
  if (!body) return fail(422, "Comment cannot be empty");
  connection.prepare('UPDATE "Comment" SET "body" = ?, "edited" = 1 WHERE "id" = ?').run(body, comment.id);
  return ok({ comment: { id: comment.id } });
};

export const remove: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const comment = connection.prepare('SELECT * FROM "Comment" WHERE "id" = ?').get(Number(request.params.id)) as Row | undefined;
  if (!comment) return fail(404, "Comment not found");
  if (!user || user.id !== comment.author_id) return fail(403, "Only the author can delete this comment.");
  connection.prepare('DELETE FROM "Comment" WHERE "id" = ?').run(comment.id);
  return ok({ deleted: comment.id });
};
