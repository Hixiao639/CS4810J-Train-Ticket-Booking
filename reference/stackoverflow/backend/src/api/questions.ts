import type Database from "better-sqlite3";
import { author, fail, ok, parseTags, score, summary, tagsOf, text, viewer, type Handler } from "./common.js";
import { now } from "../db/clock.js";

type Row = { id: number; title: string; body: string; author_id: number; asked_at: string; modified_at: string; views: number; edited: number };
const PAGE = 100;
const live = (connection: Database.Database) => connection.prepare('SELECT * FROM "Question" WHERE "deleted" = 0').all() as Row[];

// Feed: order newest (asked) | active (modified) | score; optional tag and unanswered criteria.
export const list: Handler = async (request, connection) => {
  const order = text(request.query.order) || "newest", tags = parseTags(request.query.tags ?? request.query.tag);
  const unanswered = request.query.unanswered === "1" || request.query.unanswered === "true";
  const page = Math.max(1, Number(request.query.page) || 1);
  let rows = live(connection).map(row => summary(connection, row));
  if (tags.length) rows = rows.filter(row => tags.every(tag => row.tags.includes(tag)));
  if (unanswered) rows = rows.filter(row => row.answers === 0);
  const key = order === "active" ? "modifiedAt" : "askedAt";
  rows.sort(order === "score" ? (a, b) => b.score - a.score || b.id - a.id : (a, b) => b[key].localeCompare(a[key]) || b.id - a.id);
  return ok({ questions: rows.slice((page - 1) * PAGE, page * PAGE), page, hasNext: rows.length > page * PAGE });
};

// Every whitespace-separated term must appear in the title or body; title matches rank first.
export const search: Handler = async (request, connection) => {
  const query = text(request.query.q).trim().toLowerCase();
  if (!query) return ok({ results: [] });
  const terms = query.split(/\s+/);
  const results = live(connection)
    .map(row => ({ row, title: terms.filter(term => row.title.toLowerCase().includes(term)).length, any: terms.every(term => (row.title + " " + row.body).toLowerCase().includes(term)) }))
    .filter(match => match.any)
    .sort((a, b) => Number(b.row.title.toLowerCase() === query) - Number(a.row.title.toLowerCase() === query) || b.title - a.title || b.row.id - a.row.id)
    .slice(0, 50)
    .map(match => summary(connection, match.row));
  return ok({ results });
};

function validate(title: string, body: string, tags: string[]) {
  const errors: Record<string, string> = {};
  if (title.trim().length < 15) errors.title = "Title is required (minimum 15 characters)";
  if (body.trim().length < 220) errors.body = "Question body is required (minimum 220 characters)";
  if (!tags.length) errors.tags = "Please add at least one tag";
  return errors;
}

function ensureTags(connection: Database.Database, tags: string[], delta: number) {
  for (const tag of tags) {
    connection.prepare('INSERT OR IGNORE INTO "Tag" ("name", "description", "question_count") VALUES (?, ?, 0)').run(tag, `${tag} programming questions`);
    connection.prepare('UPDATE "Tag" SET "question_count" = MAX(0, "question_count" + ?) WHERE "name" = ?').run(delta, tag);
  }
}

function writeTags(connection: Database.Database, id: number, tags: string[]) {
  connection.prepare('DELETE FROM "QuestionTag" WHERE "question_id" = ?').run(id);
  tags.forEach((tag, position) => connection.prepare('INSERT INTO "QuestionTag" ("question_id", "tag", "position") VALUES (?, ?, ?)').run(id, tag, position));
}

export const create: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in to ask a question.");
  const title = text(request.body.title).trim(), body = text(request.body.body), tags = parseTags(request.body.tags);
  const errors = validate(title, body, tags);
  if (Object.keys(errors).length) return { status: 422, body: { errors } };
  const id = connection.transaction(() => {
    const at = now();
    const questionId = Number(connection.prepare('INSERT INTO "Question" ("title", "body", "author_id", "asked_at", "modified_at") VALUES (?, ?, ?, ?, ?)').run(title, body, user.id, at, at).lastInsertRowid);
    ensureTags(connection, tags, 1);
    writeTags(connection, questionId, tags);
    connection.prepare('INSERT INTO "Revision" ("post_type", "post_id", "title", "body", "tags", "summary", "author_id", "created_at") VALUES (\'question\', ?, ?, ?, ?, ?, ?, ?)')
      .run(questionId, title, body, tags.join(","), "Initial revision", user.id, at);
    return questionId;
  })();
  return ok({ question: { id } }, 201);
};

// Question detail with answers, comments and the viewer's own vote/ownership flags.
export const get: Handler = async (request, connection) => {
  const id = Number(request.params.id);
  const row = connection.prepare('SELECT * FROM "Question" WHERE "id" = ? AND "deleted" = 0').get(id) as Row | undefined;
  if (!row) return fail(404, "Question not found");
  if (request.query.record === "1") connection.prepare('UPDATE "Question" SET "views" = "views" + 1 WHERE "id" = ?').run(id);
  const user = viewer(request, connection);
  const myVote = (type: string, postId: number) => user ? ((connection.prepare('SELECT "value" FROM "Vote" WHERE "user_id" = ? AND "post_type" = ? AND "post_id" = ?').get(user.id, type, postId) as { value: number } | undefined)?.value ?? 0) : 0;
  const comments = (type: string, postId: number) => {
    const rows = connection.prepare('SELECT * FROM "Comment" WHERE "post_type" = ? AND "post_id" = ? ORDER BY "created_at", "id"').all(type, postId) as { id: number; parent_id: number | null; author_id: number; body: string; created_at: string; edited: number; base_votes: number }[];
    const shape = (comment: typeof rows[number]) => {
      const votes = comment.base_votes + (connection.prepare('SELECT COUNT(*) AS "count" FROM "CommentVote" WHERE "comment_id" = ?').get(comment.id) as { count: number }).count;
      const mine = user?.id === comment.author_id;
      return { id: comment.id, body: comment.body, createdAt: comment.created_at, edited: comment.edited === 1, votes,
        author: (connection.prepare('SELECT "name" FROM "User" WHERE "id" = ?').get(comment.author_id) as { name: string }).name,
        mine, editable: mine && Date.parse(now()) - Date.parse(comment.created_at) < 5 * 60 * 1000,
        voted: user ? !!connection.prepare('SELECT 1 FROM "CommentVote" WHERE "user_id" = ? AND "comment_id" = ?').get(user.id, comment.id) : false };
    };
    return rows.filter(comment => comment.parent_id === null).map(comment => ({ ...shape(comment), replies: rows.filter(reply => reply.parent_id === comment.id).map(shape) }));
  };
  const answers = (connection.prepare('SELECT * FROM "Answer" WHERE "question_id" = ? AND "deleted" = 0 ORDER BY "id"').all(id) as { id: number; author_id: number; body: string; created_at: string; modified_at: string; edited: number; accepted: number }[])
    .map(answer => ({ id: answer.id, body: answer.body, createdAt: answer.created_at, modifiedAt: answer.modified_at, edited: answer.edited === 1, accepted: answer.accepted === 1,
      score: score(connection, "answer", answer.id), vote: myVote("answer", answer.id), author: author(connection, answer.author_id), mine: user?.id === answer.author_id,
      comments: comments("answer", answer.id) }));
  const views = (connection.prepare('SELECT "views" FROM "Question" WHERE "id" = ?').get(id) as { views: number }).views;
  return ok({ question: { id, title: row.title, body: row.body, askedAt: row.asked_at, modifiedAt: row.modified_at, views, edited: row.edited === 1, tags: tagsOf(connection, id),
    score: score(connection, "question", id), vote: myVote("question", id), author: author(connection, row.author_id), mine: user?.id === row.author_id,
    comments: comments("question", id), answers } });
};

export const update: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const id = Number(request.params.id);
  const row = connection.prepare('SELECT * FROM "Question" WHERE "id" = ? AND "deleted" = 0').get(id) as Row | undefined;
  if (!row) return fail(404, "Question not found");
  if (!user) return fail(401, "Log in to edit.");
  const title = text(request.body.title).trim(), body = text(request.body.body), tags = parseTags(request.body.tags);
  const errors = validate(title, body, tags);
  if (Object.keys(errors).length) return { status: 422, body: { errors } };
  connection.transaction(() => {
    const at = now();
    ensureTags(connection, tagsOf(connection, id), -1);
    ensureTags(connection, tags, 1);
    writeTags(connection, id, tags);
    connection.prepare('UPDATE "Question" SET "title" = ?, "body" = ?, "modified_at" = ?, "edited" = 1 WHERE "id" = ?').run(title, body, at, id);
    connection.prepare('INSERT INTO "Revision" ("post_type", "post_id", "title", "body", "tags", "summary", "author_id", "created_at") VALUES (\'question\', ?, ?, ?, ?, ?, ?, ?)')
      .run(id, title, body, tags.join(","), text(request.body.summary).trim() || "Edited", user.id, at);
  })();
  return ok({ question: { id } });
};

export const remove: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const id = Number(request.params.id);
  const row = connection.prepare('SELECT * FROM "Question" WHERE "id" = ? AND "deleted" = 0').get(id) as Row | undefined;
  if (!row) return fail(404, "Question not found");
  if (!user || user.id !== row.author_id) return fail(403, "Only the author can delete this question.");
  connection.transaction(() => {
    connection.prepare('UPDATE "Question" SET "deleted" = 1 WHERE "id" = ?').run(id);
    ensureTags(connection, tagsOf(connection, id), -1);
    connection.prepare('DELETE FROM "RepEvent" WHERE "vote_key" LIKE ?').run(`%:question:${id}`);
  })();
  return ok({ deleted: id });
};

export const revisions: Handler = async (request, connection) => {
  const rows = connection.prepare('SELECT "Revision"."id", "Revision"."title", "Revision"."body", "Revision"."tags", "Revision"."summary", "Revision"."created_at" AS "createdAt", "User"."name" AS "author" FROM "Revision" JOIN "User" ON "User"."id" = "Revision"."author_id" WHERE "post_type" = ? AND "post_id" = ? ORDER BY "Revision"."id" DESC')
    .all(text(request.params.type), Number(request.params.id));
  return ok({ revisions: rows });
};
