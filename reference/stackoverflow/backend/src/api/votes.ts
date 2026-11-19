import { fail, ok, score, text, viewer, type Handler } from "./common.js";
import { now } from "../db/clock.js";

const DELTA: Record<string, number> = { up: 10, down: -2 };

// Toggles the viewer's vote on a post; the author's reputation follows (+10 up, -2 down).
export const vote: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in to vote.");
  const type = text(request.params.type), id = Number(request.params.id), direction = text(request.body.direction);
  if (!["question", "answer"].includes(type) || !(direction in DELTA)) return fail(400, "Invalid vote");
  const table = type === "question" ? "Question" : "Answer";
  const post = connection.prepare(`SELECT "author_id", ${type === "answer" ? '"question_id"' : '"id" AS "question_id"'} FROM "${table}" WHERE "id" = ? AND "deleted" = 0`).get(id) as { author_id: number; question_id: number } | undefined;
  if (!post) return fail(404, "Post not found");
  const value = direction === "up" ? 1 : -1, key = `${user.id}:${type}:${id}`;
  const existing = connection.prepare('SELECT "value" FROM "Vote" WHERE "user_id" = ? AND "post_type" = ? AND "post_id" = ?').get(user.id, type, id) as { value: number } | undefined;
  connection.transaction(() => {
    connection.prepare('DELETE FROM "Vote" WHERE "user_id" = ? AND "post_type" = ? AND "post_id" = ?').run(user.id, type, id);
    connection.prepare('DELETE FROM "RepEvent" WHERE "vote_key" = ?').run(key);
    if (existing?.value !== value) {
      connection.prepare('INSERT INTO "Vote" ("user_id", "post_type", "post_id", "value", "created_at") VALUES (?, ?, ?, ?, ?)').run(user.id, type, id, value, now());
      connection.prepare('INSERT INTO "RepEvent" ("user_id", "delta", "reason", "question_id", "vote_key", "created_at") VALUES (?, ?, ?, ?, ?, ?)')
        .run(post.author_id, DELTA[direction], `${type} ${direction === "up" ? "upvoted" : "downvoted"}`, post.question_id, key, now());
    }
  })();
  return ok({ score: score(connection, type as "question" | "answer", id), vote: existing?.value === value ? 0 : value });
};

export const commentVote: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in to vote.");
  const id = Number(request.params.id);
  if (!connection.prepare('SELECT 1 FROM "Comment" WHERE "id" = ?').get(id)) return fail(404, "Comment not found");
  const voted = !!connection.prepare('SELECT 1 FROM "CommentVote" WHERE "user_id" = ? AND "comment_id" = ?').get(user.id, id);
  if (voted) connection.prepare('DELETE FROM "CommentVote" WHERE "user_id" = ? AND "comment_id" = ?').run(user.id, id);
  else connection.prepare('INSERT INTO "CommentVote" ("user_id", "comment_id") VALUES (?, ?)').run(user.id, id);
  return ok({ voted: !voted });
};
