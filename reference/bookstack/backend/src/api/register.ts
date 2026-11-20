import type { Express, Request, Response, NextFunction } from "express";
import type Database from "better-sqlite3";
import type { ApiHandler } from "./types.js";
import { handle as h0 } from "./session-current.js";
import { handle as h1 } from "./session-login.js";
import { handle as h2 } from "./session-logout.js";
import { handle as h3 } from "./dashboard.js";
import { handle as h4 } from "./favorite-list.js";
import { handle as h5 } from "./favorite-set.js";
import { handle as h6 } from "./shelf-list.js";
import { handle as h7 } from "./shelf-create.js";
import { handle as h8 } from "./shelf-get.js";
import { handle as h9 } from "./shelf-update.js";
import { handle as h10 } from "./shelf-delete.js";
import { handle as h11 } from "./book-list.js";
import { handle as h12 } from "./book-create.js";
import { handle as h13 } from "./book-get.js";
import { handle as h14 } from "./book-update.js";
import { handle as h15 } from "./book-delete.js";
import { handle as h16 } from "./chapter-create.js";
import { handle as h17 } from "./chapter-get.js";
import { handle as h18 } from "./page-create.js";
import { handle as h19 } from "./page-get.js";
import { handle as h20 } from "./page-update.js";
import { handle as h21 } from "./page-delete.js";

const routes: [method: "get" | "post" | "patch" | "put" | "delete", path: string, handler: ApiHandler][] = [
  ["get", "/api/session", h0],
  ["post", "/api/session", h1],
  ["delete", "/api/session", h2],
  ["get", "/api/dashboard", h3],
  ["get", "/api/favorites", h4],
  ["put", "/api/favorites/:type/:id", h5],
  ["get", "/api/shelves", h6],
  ["post", "/api/shelves", h7],
  ["get", "/api/shelves/:id", h8],
  ["patch", "/api/shelves/:id", h9],
  ["delete", "/api/shelves/:id", h10],
  ["get", "/api/books", h11],
  ["post", "/api/books", h12],
  ["get", "/api/books/:id", h13],
  ["patch", "/api/books/:id", h14],
  ["delete", "/api/books/:id", h15],
  ["post", "/api/books/:id/chapters", h16],
  ["get", "/api/chapters/:id", h17],
  ["post", "/api/books/:id/pages", h18],
  ["get", "/api/pages/:id", h19],
  ["patch", "/api/pages/:id", h20],
  ["delete", "/api/pages/:id", h21],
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
