import { fail, ok, text, viewer, type Handler } from "./common.js";
import { now } from "../db/clock.js";

type Row = { id: number; question_id: number; author_id: number; body: string; accepted: number };
const find = (connection: Parameters<Handler>[1], id: number) => connection.prepare('SELECT * FROM "Answer" WHERE "id" = ? AND "deleted" = 0').get(id) as Row | undefined;

export const create: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in to answer.");
  const questionId = Number(request.params.id), body = text(request.body.body).trim();
  if (!connection.prepare('SELECT 1 FROM "Question" WHERE "id" = ? AND "deleted" = 0').get(questionId)) return fail(404, "Question not found");
  if (!body) return fail(422, "Body cannot be empty");
  const at = now();
  const id = Number(connection.prepare('INSERT INTO "Answer" ("question_id", "author_id", "body", "created_at", "modified_at") VALUES (?, ?, ?, ?, ?)').run(questionId, user.id, body, at, at).lastInsertRowid);
  connection.prepare('INSERT INTO "Revision" ("post_type", "post_id", "body", "summary", "author_id", "created_at") VALUES (\'answer\', ?, ?, ?, ?, ?)').run(id, body, "Initial revision", user.id, at);
  connection.prepare('UPDATE "Question" SET "modified_at" = ? WHERE "id" = ?').run(at, questionId);
  return ok({ answer: { id } }, 201);
};

// Saving always records a revision and the edited marker, even for an unchanged body (REQ-4.5).
export const update: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const answer = find(connection, Number(request.params.id));
  if (!answer) return fail(404, "Answer not found");
  if (!user || user.id !== answer.author_id) return fail(403, "Only the author can edit this answer.");
  const body = text(request.body.body).trim();
  if (!body) return fail(422, "Body cannot be empty");
  const at = now();
  connection.prepare('UPDATE "Answer" SET "body" = ?, "modified_at" = ?, "edited" = 1 WHERE "id" = ?').run(body, at, answer.id);
  connection.prepare('INSERT INTO "Revision" ("post_type", "post_id", "body", "summary", "author_id", "created_at") VALUES (\'answer\', ?, ?, ?, ?, ?)').run(answer.id, body, text(request.body.summary).trim() || "Edited", user.id, at);
  return ok({ answer: { id: answer.id } });
};

// Owners delete unaccepted answers; reputation from votes on the answer is reversed.
export const remove: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const answer = find(connection, Number(request.params.id));
  if (!answer) return fail(404, "Answer not found");
  if (!user || user.id !== answer.author_id) return fail(403, "Only the author can delete this answer.");
  if (answer.accepted) return fail(409, "Accepted answers cannot be deleted.");
  connection.transaction(() => {
    connection.prepare('UPDATE "Answer" SET "deleted" = 1 WHERE "id" = ?').run(answer.id);
    connection.prepare('DELETE FROM "RepEvent" WHERE "vote_key" LIKE ?').run(`%:answer:${answer.id}`);
  })();
  return ok({ deleted: answer.id });
};

// Only the question owner accepts; accepting another answer moves the single marker.
export const accept: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const answer = find(connection, Number(request.params.id));
  if (!answer) return fail(404, "Answer not found");
  const owner = (connection.prepare('SELECT "author_id" FROM "Question" WHERE "id" = ?').get(answer.question_id) as { author_id: number }).author_id;
  if (!user || user.id !== owner) return fail(403, "Only the question owner can accept an answer.");
  const accepted = !answer.accepted;
  connection.transaction(() => {
    connection.prepare('UPDATE "Answer" SET "accepted" = 0 WHERE "question_id" = ?').run(answer.question_id);
    if (accepted) connection.prepare('UPDATE "Answer" SET "accepted" = 1 WHERE "id" = ?').run(answer.id);
  })();
  return ok({ accepted });
};
