import type { Express, Request, Response, NextFunction } from "express";
import type Database from "better-sqlite3";
import type { ApiHandler } from "./types.js";
import { handle as listNotes } from "./list-notes.js";
import { handle as createNote } from "./create-note.js";
import { handle as updateNote } from "./update-note.js";
import { handle as emptyTrash } from "./empty-trash.js";
import { handle as listLabels } from "./list-labels.js";
import { handle as createLabel } from "./create-label.js";
import { handle as renameLabel } from "./rename-label.js";
import { handle as deleteLabel } from "./delete-label.js";
import { handle as getSettings } from "./get-settings.js";
import { handle as saveSettings } from "./save-settings.js";

const routes: [method: "get" | "post" | "patch" | "put" | "delete", path: string, handler: ApiHandler][] = [
  ["get", "/api/notes", listNotes],
  ["post", "/api/notes", createNote],
  ["patch", "/api/notes/:id", updateNote],
  ["delete", "/api/trash", emptyTrash],
  ["get", "/api/labels", listLabels],
  ["post", "/api/labels", createLabel],
  ["patch", "/api/labels/:id", renameLabel],
  ["delete", "/api/labels/:id", deleteLabel],
  ["get", "/api/settings", getSettings],
  ["put", "/api/settings", saveSettings],
];

export function registerApis(app: Express, connection: Database.Database): void {
  for (const [method, path, handler] of routes) {
    app[method](path, async (req: Request, res: Response, next: NextFunction) => {
      try {
        const result = await handler({
          params: Object.fromEntries(Object.entries(req.params).map(([key, value]) => [key, String(value)])),
          query: req.query, body: req.body ?? {},
          headers: Object.fromEntries(Object.entries(req.headers).map(([key, value]) => [key, Array.isArray(value) ? value.join("; ") : value])),
        }, connection);
        for (const [key, value] of Object.entries(result.headers ?? {})) res.setHeader(key, value);
        res.status(result.status).json(result.body);
      } catch (error) { next(error); }
    });
  }
}
