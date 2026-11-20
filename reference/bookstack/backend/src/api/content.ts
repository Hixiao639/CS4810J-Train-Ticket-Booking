import type Database from "better-sqlite3";
import type { SessionUser } from "./auth.js";

export type ItemType = "shelf" | "book" | "chapter" | "page";
export const TABLES: Record<ItemType, { table: string; name: string }> = {
  shelf: { table: "Shelf", name: "name" }, book: { table: "Book", name: "name" },
  chapter: { table: "Chapter", name: "name" }, page: { table: "Page", name: "title" },
};

export function nextSeq(connection: Database.Database): number {
  connection.prepare('INSERT INTO "Counter" ("name", "value") VALUES (\'seq\', 1) ON CONFLICT ("name") DO UPDATE SET "value" = "value" + 1').run();
  return (connection.prepare('SELECT "value" FROM "Counter" WHERE "name" = \'seq\'').get() as { value: number }).value;
}

export const text = (value: unknown) => (typeof value === "string" ? value : "");

export function isFavorite(connection: Database.Database, user: SessionUser | undefined, type: ItemType, id: number): boolean {
  if (!user) return false;
  return !!connection.prepare('SELECT 1 FROM "Favorite" WHERE "user_id" = ? AND "item_type" = ? AND "item_id" = ?').get(user.id, type, id);
}

// Authenticated visits to shelves, books, chapters and pages (REQ-7.1).
export function recordView(connection: Database.Database, user: SessionUser | undefined, type: ItemType, id: number): void {
  if (!user) return;
  connection.prepare(`INSERT INTO "View" ("user_id", "item_type", "item_id", "count", "last_seq") VALUES (?, ?, ?, 1, ?)
    ON CONFLICT ("user_id", "item_type", "item_id") DO UPDATE SET "count" = "count" + 1, "last_seq" = excluded."last_seq"`)
    .run(user.id, type, id, nextSeq(connection));
}

export function itemName(connection: Database.Database, type: ItemType, id: number): string | undefined {
  const { table, name } = TABLES[type];
  const row = connection.prepare(`SELECT "${name}" AS "name" FROM "${table}" WHERE "id" = ?`).get(id) as { name: string } | undefined;
  return row?.name;
}

export function itemExists(connection: Database.Database, type: ItemType, id: number, user?: SessionUser): boolean {
  if (type === "page") {
    const page = connection.prepare('SELECT "draft", "owner_id" FROM "Page" WHERE "id" = ?').get(id) as { draft: number; owner_id: number | null } | undefined;
    return !!page && (!page.draft || page.owner_id === user?.id);
  }
  return itemName(connection, type, id) !== undefined;
}

export function visiblePages(connection: Database.Database, user: SessionUser | undefined, column: "book_id" | "chapter_id", id: number) {
  return connection.prepare(`SELECT "id", "title", "draft", "chapter_id" AS "chapterId" FROM "Page" WHERE "${column}" = ? AND ("draft" = 0 OR "owner_id" = ?) ORDER BY "id"`)
    .all(id, user?.id ?? -1) as { id: number; title: string; draft: number; chapterId: number | null }[];
}
