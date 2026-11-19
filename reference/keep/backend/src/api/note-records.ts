import type Database from "better-sqlite3";

export interface NoteRecord {
  id: number; title: string; content: string; pinned: boolean; color: string;
  state: "active" | "archived" | "trashed"; labels: string[];
}

interface NoteRow { id: number; title: string; content: string; pinned: number; color: string; state: NoteRecord["state"] }

export function readNote(connection: Database.Database, id: number): NoteRecord | undefined {
  const row = connection.prepare('SELECT "id", "title", "content", "pinned", "color", "state" FROM "Note" WHERE "id" = ?').get(id) as NoteRow | undefined;
  return row ? toRecord(connection, row) : undefined;
}

export function readNotes(connection: Database.Database): NoteRecord[] {
  const rows = connection.prepare('SELECT "id", "title", "content", "pinned", "color", "state" FROM "Note" ORDER BY "id" DESC').all() as NoteRow[];
  return rows.map(row => toRecord(connection, row));
}

function toRecord(connection: Database.Database, row: NoteRow): NoteRecord {
  const labels = connection.prepare(
    'SELECT "Label"."name" FROM "NoteLabel" JOIN "Label" ON "Label"."id" = "NoteLabel"."label_id" WHERE "NoteLabel"."note_id" = ? ORDER BY "Label"."is_default" DESC, "Label"."id"'
  ).all(row.id) as { name: string }[];
  return { ...row, pinned: row.pinned === 1, labels: labels.map(label => label.name) };
}

// Replace a note's label set by label name; unknown names are ignored.
export function writeLabels(connection: Database.Database, noteId: number, names: unknown): void {
  if (!Array.isArray(names)) return;
  connection.prepare('DELETE FROM "NoteLabel" WHERE "note_id" = ?').run(noteId);
  const find = connection.prepare('SELECT "id" FROM "Label" WHERE "name" = ?');
  const insert = connection.prepare('INSERT OR IGNORE INTO "NoteLabel" ("note_id", "label_id") VALUES (?, ?)');
  for (const name of names) {
    const label = find.get(String(name)) as { id: number } | undefined;
    if (label) insert.run(noteId, label.id);
  }
}
