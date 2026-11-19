import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser, type SessionUser } from "./auth.js";

export type Handler = (request: ApiRequest, connection: Database.Database) => Promise<ApiResponse>;
export const ok = (body: unknown, status = 200): ApiResponse => ({ status, body });
export const fail = (status: number, error: string, field?: string): ApiResponse => ({ status, body: { error, field } });
export const text = (value: unknown) => (typeof value === "string" ? value : "");
export const viewer = (request: ApiRequest, connection: Database.Database): SessionUser | undefined => currentUser(request, connection);

export function reputation(connection: Database.Database, userId: number): number {
  const row = connection.prepare('SELECT "base_reputation" + COALESCE((SELECT SUM("delta") FROM "RepEvent" WHERE "user_id" = "User"."id" AND "seeded" = 0), 0) AS "value" FROM "User" WHERE "id" = ?').get(userId) as { value: number } | undefined;
  return row?.value ?? 0;
}

export function score(connection: Database.Database, type: "question" | "answer", id: number): number {
  const table = type === "question" ? "Question" : "Answer";
  const row = connection.prepare(`SELECT "base_score" + COALESCE((SELECT SUM("value") FROM "Vote" WHERE "post_type" = ? AND "post_id" = ?), 0) AS "value" FROM "${table}" WHERE "id" = ?`).get(type, id, id) as { value: number };
  return row.value;
}

export function tagsOf(connection: Database.Database, questionId: number): string[] {
  return (connection.prepare('SELECT "tag" FROM "QuestionTag" WHERE "question_id" = ? ORDER BY "position"').all(questionId) as { tag: string }[]).map(row => row.tag);
}

export function badgesOf(connection: Database.Database, userId: number) {
  return connection.prepare('SELECT "UserBadge"."badge" AS "name", "Badge"."tier" FROM "UserBadge" JOIN "Badge" ON "Badge"."name" = "UserBadge"."badge" WHERE "user_id" = ? ORDER BY "awarded_at"').all(userId) as { name: string; tier: string }[];
}

export function author(connection: Database.Database, userId: number) {
  const user = connection.prepare('SELECT "id", "name", "created_at" AS "createdAt" FROM "User" WHERE "id" = ?').get(userId) as { id: number; name: string; createdAt: string };
  return { ...user, reputation: reputation(connection, userId), badges: badgesOf(connection, userId).length };
}

export function parseTags(value: unknown): string[] {
  return [...new Set(text(value).split(/[,\s]+/).map(tag => tag.trim().toLowerCase()).filter(Boolean))];
}

export function summary(connection: Database.Database, row: { id: number; title: string; asked_at: string; modified_at: string; views: number; author_id: number }) {
  const answers = (connection.prepare('SELECT COUNT(*) AS "count" FROM "Answer" WHERE "question_id" = ? AND "deleted" = 0').get(row.id) as { count: number }).count;
  const name = (connection.prepare('SELECT "name" FROM "User" WHERE "id" = ?').get(row.author_id) as { name: string }).name;
  return { id: row.id, title: row.title, askedAt: row.asked_at, modifiedAt: row.modified_at, views: row.views, score: score(connection, "question", row.id),
    answers, tags: tagsOf(connection, row.id), author: name };
}
