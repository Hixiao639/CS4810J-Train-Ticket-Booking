import type { Express, Request, Response, NextFunction } from "express";
import type Database from "better-sqlite3";
import type { ApiHandler } from "./types.js";
import * as account from "./account.js";
import * as profile from "./profile.js";
import * as passengers from "./passengers.js";
import * as trains from "./trains.js";
import * as orders from "./orders.js";

const routes: [method: "get" | "post" | "patch" | "put" | "delete", path: string, handler: ApiHandler][] = [
  ["get", "/api/session", account.current], ["post", "/api/session", account.login], ["delete", "/api/session", account.logout],
  ["post", "/api/users", account.register], ["post", "/api/recovery", account.recover],
  ["get", "/api/profile", profile.get], ["put", "/api/profile", profile.update], ["post", "/api/profile/password", profile.changePassword],
  ["post", "/api/profile/mailbox", profile.changeMailbox], ["post", "/api/profile/mobile", profile.changeMobile],
  ["get", "/api/passengers", passengers.list], ["post", "/api/passengers", passengers.create], ["post", "/api/passengers/delete", passengers.remove],
  ["get", "/api/trains", trains.search], ["get", "/api/trains/:id", trains.get],
  ["get", "/api/orders", orders.list], ["post", "/api/orders", orders.create], ["get", "/api/orders/:id", orders.get],
  ["post", "/api/orders/:id/pay", orders.pay], ["post", "/api/orders/:id/cancel", orders.cancel], ["post", "/api/orders/:id/refund", orders.refund],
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
