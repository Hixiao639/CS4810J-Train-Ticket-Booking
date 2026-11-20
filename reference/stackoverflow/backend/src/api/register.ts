import type { Express, Request, Response, NextFunction } from "express";
import type Database from "better-sqlite3";
import type { ApiHandler } from "./types.js";
import * as account from "./account.js";
import * as questions from "./questions.js";
import * as answers from "./answers.js";
import * as votes from "./votes.js";
import * as comments from "./comments.js";
import * as tags from "./tags.js";
import * as users from "./users.js";

const routes: [method: "get" | "post" | "patch" | "put" | "delete", path: string, handler: ApiHandler][] = [
  ["get", "/api/session", account.current], ["post", "/api/session", account.login], ["delete", "/api/session", account.logout], ["post", "/api/users", account.signup],
  ["get", "/api/questions", questions.list], ["get", "/api/search", questions.search], ["post", "/api/questions", questions.create],
  ["get", "/api/questions/:id", questions.get], ["put", "/api/questions/:id", questions.update], ["delete", "/api/questions/:id", questions.remove],
  ["get", "/api/revisions/:type/:id", questions.revisions],
  ["post", "/api/questions/:id/answers", answers.create], ["put", "/api/answers/:id", answers.update], ["delete", "/api/answers/:id", answers.remove], ["post", "/api/answers/:id/accept", answers.accept],
  ["post", "/api/votes/:type/:id", votes.vote], ["post", "/api/comments/:id/vote", votes.commentVote],
  ["post", "/api/comments", comments.create], ["put", "/api/comments/:id", comments.update], ["delete", "/api/comments/:id", comments.remove],
  ["get", "/api/tags", tags.list], ["get", "/api/tag-suggestions", tags.suggest], ["get", "/api/tags/:name", tags.get], ["put", "/api/tags/:name/watch", tags.watch],
  ["get", "/api/sidebar", tags.sidebar], ["post", "/api/filters", tags.saveFilter],
  ["get", "/api/users", users.list], ["get", "/api/users/:id", users.get], ["put", "/api/users/:id", users.update], ["get", "/api/badges", users.badges],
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
