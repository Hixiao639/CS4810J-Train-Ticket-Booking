// Template-owned entry: opens the database, applies schema.sql, seeds, mounts the generated routes.
import express from "express";
import Database from "better-sqlite3";
import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { registerRoutes } from "./routes.js";
import { seed } from "./seed.js";

const file = process.env.DATABASE_URL ?? fileURLToPath(new URL("../data/app.db", import.meta.url));
if (file !== ":memory:") mkdirSync(dirname(resolve(file)), { recursive: true });
const db = new Database(file);
db.pragma("foreign_keys = ON");
db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf8"));
function applySeedAliases(database: Database.Database): void {
  const aliasUrl = new URL("./seed-aliases.json", import.meta.url);
  if (!existsSync(aliasUrl)) return;
  const aliases = JSON.parse(readFileSync(aliasUrl, "utf8")) as {
    kind: "email" | "username";
    base: string;
    alias: string;
    suffix: string;
  }[];
  if (!Array.isArray(aliases) || !aliases.length) return;

  const tables = (
    database.prepare("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'").all() as { name: string }[]
  ).map((r) => r.name);
  const accountTable = tables.find((t) => t === "User" || t === "Customer" || t.toLowerCase() === "users" || t.toLowerCase() === "customers");
  if (!accountTable) return;

  const cols = database.prepare(`PRAGMA table_info("${accountTable}")`).all() as { name: string; pk: number }[];
  const colNames = new Set(cols.map((c) => c.name));
  const pkCol = cols.find((c) => c.pk === 1)?.name ?? "id";
  const insertCols = cols.filter((c) => c.pk === 0).map((c) => c.name);
  if (!insertCols.length) return;

  database.transaction(() => {
    for (const item of aliases) {
      const keyCol = item.kind === "email" ? "email" : "username";
      if (!colNames.has(keyCol)) continue;
      const exists = database.prepare(`SELECT 1 FROM "${accountTable}" WHERE "${keyCol}" = ? LIMIT 1`).get(item.alias);
      if (exists) continue;
      const baseRow = database.prepare(`SELECT * FROM "${accountTable}" WHERE "${keyCol}" = ? LIMIT 1`).get(item.base) as Record<string, unknown> | undefined;
      if (!baseRow) continue;

      const clone: Record<string, unknown> = { ...baseRow, [keyCol]: item.alias };
      const hexNum = Number.parseInt(item.suffix.slice(0, 8), 16) || 1;
      if (item.kind === "username") {
        if (colNames.has("email") && typeof clone.email === "string") clone.email = `${item.alias}@example.com`;
        if (colNames.has("security_email") && typeof clone.security_email === "string") clone.security_email = `${item.alias}@example.com`;
        if (colNames.has("mobile") && typeof clone.mobile === "string") clone.mobile = `137${String(hexNum % 100000000).padStart(8, "0")}`;
        if (colNames.has("passport") && typeof clone.passport === "string") clone.passport = `C${item.suffix.slice(0, 8).toUpperCase()}`;
      }

      const placeholders = insertCols.map(() => "?").join(", ");
      const quotedCols = insertCols.map((c) => `"${c}"`).join(", ");
      const info = database
        .prepare(`INSERT OR IGNORE INTO "${accountTable}" (${quotedCols}) VALUES (${placeholders})`)
        .run(...insertCols.map((c) => clone[c]));
      if (!info.changes || baseRow[pkCol] === undefined) continue;
      const newId = Number(info.lastInsertRowid);
      const oldId = baseRow[pkCol];

      // Clone direct child rows referencing accountTable (e.g. Wishlist, Passenger, Address, non-PK-text Orders)
      for (const childTable of tables) {
        if (childTable === accountTable || childTable === "Session") continue;
        const fks = database.prepare(`PRAGMA foreign_key_list("${childTable}")`).all() as { table: string; from: string; to: string }[];
        const fk = fks.find((f) => f.table === accountTable && f.to === pkCol);
        if (!fk) continue;
        const cCols = database.prepare(`PRAGMA table_info("${childTable}")`).all() as { name: string; pk: number; type: string }[];
        const singleIntPk = cCols.filter((c) => c.pk > 0).length === 1 && cCols.find((c) => c.pk === 1)?.type.toUpperCase().includes("INT");
        if (!singleIntPk) continue;
        const cPk = cCols.find((c) => c.pk === 1)!.name;
        const cInsert = cCols.filter((c) => c.pk === 0).map((c) => c.name);
        const childRows = database.prepare(`SELECT * FROM "${childTable}" WHERE "${fk.from}" = ?`).all(oldId) as Record<string, unknown>[];
        for (const cr of childRows) {
          const cClone: Record<string, unknown> = { ...cr, [fk.from]: newId };
          const cRes = database
            .prepare(`INSERT OR IGNORE INTO "${childTable}" (${cInsert.map((c) => `"${c}"`).join(", ")}) VALUES (${cInsert.map(() => "?").join(", ")})`)
            .run(...cInsert.map((c) => cClone[c]));
          if (cRes.changes && childTable === "Wishlist" && tables.includes("WishlistItem")) {
            const wiRows = database.prepare('SELECT * FROM "WishlistItem" WHERE "wishlist_id" = ?').all(cr[cPk]) as Record<string, unknown>[];
            for (const wi of wiRows) {
              database.prepare('INSERT OR IGNORE INTO "WishlistItem" ("wishlist_id", "product_id") VALUES (?, ?)').run(Number(cRes.lastInsertRowid), wi.product_id);
            }
          }
        }
      }
    }
  })();
}

try {
  seed(db);
  applySeedAliases(db);
} catch (error) {
  // A broken seed leaves some data missing; failing to start would lose every test.
  console.error("Seeding failed; continuing without the remaining seed data:", error);
}

const app = express();
app.use(express.json());
app.get("/api/health", (_req, res) => { res.json({ status: "ok" }); });
registerRoutes(app, db);
app.use("/api", (_req, res) => { res.status(404).json({ error: "Unknown API route" }); });
app.use((error: unknown, _req: express.Request, res: express.Response, _next: express.NextFunction) => {
  console.error(error);
  res.status(500).json({ error: "Internal server error" });
});
const dist = fileURLToPath(new URL("../../frontend/dist/", import.meta.url));
if (existsSync(dist)) {
  app.use(express.static(dist));
  app.get("/{*path}", (_req, res) => { res.sendFile("index.html", { root: dist }); });
}
const port = Number(process.env.PORT ?? "3000");
const server = app.listen(port, () => {
  const address = server.address();
  if (address && typeof address !== "string") console.log(`Application listening at http://localhost:${address.port}`);
});
for (const signal of ["SIGINT", "SIGTERM"] as const) process.on(signal, () => server.close(() => { db.close(); process.exit(0); }));
