import type { Express } from "express";
import type Database from "better-sqlite3";
import { randomUUID } from "node:crypto";
import { parseCsv } from "./csv.js";

type Row = { id: string; name: string; updated_at: string; updated_ms: number; rev: number; doc: string };

const stamp = () => {
  const now = new Date();
  return { text: now.toISOString().replace("T", " ").slice(0, 19) + " UTC", ms: now.getTime() };
};

function newSheet(name: string, cells: Record<string, string> = {}) {
  return { id: randomUUID().slice(0, 8), name, cells, anchor: { r: 0, c: 0 }, focus: { r: 0, c: 0 }, rules: [], filter: null, pivot: null };
}

export function registerRoutes(app: Express, db: Database.Database): void {
  const insert = (name: string, cells: Record<string, string> = {}) => {
    const sheet = newSheet("Sheet1", cells);
    const id = randomUUID();
    const time = stamp();
    db.prepare('INSERT INTO "Workbook" ("id", "name", "updated_at", "updated_ms", "rev", "doc") VALUES (?, ?, ?, ?, 0, ?)')
      .run(id, name, time.text, time.ms, JSON.stringify({ sheets: [sheet], activeSheetId: sheet.id }));
    return id;
  };
  const find = (id: string) => db.prepare('SELECT * FROM "Workbook" WHERE "id" = ?').get(id) as Row | undefined;

  app.get("/api/workbooks", (_req, res) => {
    const rows = db.prepare('SELECT "id", "name", "updated_at" FROM "Workbook" ORDER BY "updated_ms" DESC, "rowid" DESC').all() as Row[];
    res.json({ workbooks: rows.map(row => ({ id: row.id, name: row.name, updatedAt: row.updated_at })) });
  });

  app.post("/api/workbooks", (req, res) => {
    const name = String(req.body?.name ?? "").trim() || "Untitled workbook";
    res.status(201).json({ id: insert(name) });
  });

  app.post("/api/workbooks/import", (req, res) => {
    const fileName = String(req.body?.fileName ?? "");
    const rows = parseCsv(String(req.body?.text ?? ""));
    if (!rows) { res.status(400).json({ error: "Invalid CSV file format. Import failed." }); return; }
    const cells: Record<string, string> = {};
    rows.forEach((row, r) => row.forEach((value, c) => {
      // Imported text is data: a leading "=" stays literal text rather than becoming a formula.
      if (value !== "") cells[`${r},${c}`] = value.startsWith("=") || value.startsWith("'") ? `'${value}` : value;
    }));
    const name = fileName.replace(/\.csv$/i, "").trim() || "Imported workbook";
    res.status(201).json({ id: insert(name, cells) });
  });

  app.get("/api/workbooks/:id", (req, res) => {
    const row = find(req.params.id);
    if (!row) { res.status(404).json({ error: "Workbook not found" }); return; }
    res.json({ id: row.id, name: row.name, updatedAt: row.updated_at, rev: row.rev, doc: JSON.parse(row.doc) });
  });

  // Saves the whole document. Requests carry a client revision; an older revision never
  // overwrites a newer one, so out-of-order view saves cannot undo an edit.
  app.put("/api/workbooks/:id", (req, res) => {
    const row = find(req.params.id);
    if (!row) { res.status(404).json({ error: "Workbook not found" }); return; }
    const rev = Number(req.body?.rev ?? 0);
    const doc = req.body?.doc;
    if (!doc || !Array.isArray(doc.sheets) || doc.sheets.length === 0) { res.status(400).json({ error: "Invalid workbook" }); return; }
    if (rev <= row.rev) { res.json({ updatedAt: row.updated_at, stale: true }); return; }
    if (req.body?.touch) {
      const time = stamp();
      db.prepare('UPDATE "Workbook" SET "doc" = ?, "rev" = ?, "updated_at" = ?, "updated_ms" = ? WHERE "id" = ?').run(JSON.stringify(doc), rev, time.text, time.ms, row.id);
      res.json({ updatedAt: time.text });
    } else {
      db.prepare('UPDATE "Workbook" SET "doc" = ?, "rev" = ? WHERE "id" = ?').run(JSON.stringify(doc), rev, row.id);
      res.json({ updatedAt: row.updated_at });
    }
  });

  app.put("/api/workbooks/:id/name", (req, res) => {
    const row = find(req.params.id);
    if (!row) { res.status(404).json({ error: "Workbook not found" }); return; }
    const name = String(req.body?.name ?? "").trim();
    if (!name) { res.status(400).json({ error: "Workbook name cannot be empty" }); return; }
    const time = stamp();
    db.prepare('UPDATE "Workbook" SET "name" = ?, "updated_at" = ?, "updated_ms" = ? WHERE "id" = ?').run(name, time.text, time.ms, row.id);
    res.json({ name, updatedAt: time.text });
  });
}
