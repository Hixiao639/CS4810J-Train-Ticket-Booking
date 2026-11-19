import type Database from "better-sqlite3";
import { badgesOf, fail, ok, reputation, score, text, viewer, type Handler } from "./common.js";

export const list: Handler = async (_request, connection) => {
  const rows = connection.prepare('SELECT "id", "name", "email", "location" FROM "User" ORDER BY "id"').all() as { id: number }[];
  return ok({ users: rows.map(row => ({ ...row, reputation: reputation(connection, row.id) })) });
};

const title = (connection: Database.Database, id: number) => (connection.prepare('SELECT "title" FROM "Question" WHERE "id" = ?').get(id) as { title: string } | undefined)?.title ?? "";

// Profile with activity; the Votes log is only returned to its owner (REQ-7.4).
export const get: Handler = async (request, connection) => {
  const id = Number(request.params.id);
  const user = connection.prepare('SELECT "id", "name", "email", "full_name" AS "fullName", "location", "title", "about", "website", "x", "github", "created_at" AS "createdAt" FROM "User" WHERE "id" = ?').get(id) as Record<string, unknown> | undefined;
  if (!user) return fail(404, "User not found");
  const me = viewer(request, connection), owner = me?.id === id;
  const answers = (connection.prepare('SELECT "Answer"."id", "Answer"."body", "Answer"."accepted", "Answer"."question_id" AS "questionId" FROM "Answer" JOIN "Question" ON "Question"."id" = "Answer"."question_id" WHERE "Answer"."author_id" = ? AND "Answer"."deleted" = 0 AND "Question"."deleted" = 0 ORDER BY "Answer"."id" DESC').all(id) as { id: number; body: string; accepted: number; questionId: number }[])
    .map(answer => ({ ...answer, accepted: answer.accepted === 1, score: score(connection, "answer", answer.id), questionTitle: title(connection, answer.questionId) }));
  const questions = (connection.prepare('SELECT "id", "title", "views" FROM "Question" WHERE "author_id" = ? AND "deleted" = 0 ORDER BY "id" DESC').all(id) as { id: number; title: string; views: number }[])
    .map(question => ({ ...question, score: score(connection, "question", question.id), answers: (connection.prepare('SELECT COUNT(*) AS "count" FROM "Answer" WHERE "question_id" = ? AND "deleted" = 0').get(question.id) as { count: number }).count }));
  const history = (connection.prepare('SELECT "id", "delta", "reason", "question_id" AS "questionId", "created_at" AS "createdAt" FROM "RepEvent" WHERE "user_id" = ? ORDER BY "created_at" DESC, "id" DESC').all(id) as { questionId: number }[])
    .map(event => ({ ...event, questionTitle: title(connection, event.questionId) }));
  const responses = (connection.prepare(`SELECT "Comment"."id", "Comment"."body", "Commenter"."name" AS "author",
      CASE WHEN "Comment"."post_type" = 'question' THEN "Comment"."post_id" ELSE (SELECT "question_id" FROM "Answer" WHERE "id" = "Comment"."post_id") END AS "questionId"
    FROM "Comment" JOIN "User" AS "Commenter" ON "Commenter"."id" = "Comment"."author_id"
    WHERE "Comment"."author_id" != ? AND ((("Comment"."post_type" = 'question') AND "Comment"."post_id" IN (SELECT "id" FROM "Question" WHERE "author_id" = ?))
      OR (("Comment"."post_type" = 'answer') AND "Comment"."post_id" IN (SELECT "id" FROM "Answer" WHERE "author_id" = ?))) ORDER BY "Comment"."id" DESC`).all(id, id, id) as { questionId: number }[])
    .map(response => ({ ...response, questionTitle: title(connection, response.questionId) }));
  const votes = owner ? (connection.prepare('SELECT "post_type" AS "type", "post_id" AS "postId", "value", "created_at" AS "createdAt" FROM "Vote" WHERE "user_id" = ? ORDER BY "created_at" DESC').all(id) as { type: string; postId: number; value: number }[])
    .map(vote => ({ ...vote, questionId: vote.type === "question" ? vote.postId : (connection.prepare('SELECT "question_id" FROM "Answer" WHERE "id" = ?').get(vote.postId) as { question_id: number }).question_id }))
    .map(vote => ({ ...vote, questionTitle: title(connection, vote.questionId) })) : null;
  const badges = badgesOf(connection, id);
  const notification = owner ? connection.prepare('SELECT "badge" FROM "UserBadge" WHERE "user_id" = ? AND "notified" = 0 ORDER BY "awarded_at" DESC LIMIT 1').get(id) as { badge: string } | undefined : undefined;
  return ok({ profile: { ...user, email: owner ? user.email : user.email, owner, reputation: reputation(connection, id), badges, notification: notification?.badge ?? null,
    answers, questions, history, responses, votes } });
};

const URL_FIELDS = ["website", "x", "github"] as const;
const FIELDS = ["name", "fullName", "location", "title", "about", ...URL_FIELDS] as const;
const COLUMNS: Record<string, string> = { name: "name", fullName: "full_name", location: "location", title: "title", about: "about", website: "website", x: "x", github: "github" };

export const update: Handler = async (request, connection) => {
  const me = viewer(request, connection), id = Number(request.params.id);
  if (!me || me.id !== id) return fail(403, "You can only edit your own profile.");
  const name = text(request.body.name).trim();
  if (!name) return fail(422, "Display name cannot be empty");
  connection.transaction(() => {
    for (const field of FIELDS) {
      let value = text(request.body[field]).trim();
      if ((URL_FIELDS as readonly string[]).includes(field) && value && !/^https?:\/\//i.test(value)) value = `https://${value}`;
      connection.prepare(`UPDATE "User" SET "${COLUMNS[field]}" = ? WHERE "id" = ?`).run(value, id);
    }
  })();
  return ok({ updated: true });
};

export const badges: Handler = async (_request, connection) =>
  ok({ badges: connection.prepare('SELECT "name", "tier", "description", "earn_count" AS "count" FROM "Badge" ORDER BY CASE "tier" WHEN \'Gold\' THEN 0 WHEN \'Silver\' THEN 1 ELSE 2 END, "name"').all() });
