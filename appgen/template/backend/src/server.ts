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
try {
  seed(db);
} catch (error) {
  // A broken seed leaves some data missing; failing to start would lose the whole run.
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
