import type { Express, Request, Response, NextFunction } from "express";
import type Database from "better-sqlite3";
import type { ApiHandler } from "./types.js";
import * as account from "./account.js";
import * as flights from "./flights.js";
import * as orders from "./orders.js";
import * as info from "./common-info.js";
import * as profile from "./profile.js";
import * as services from "./services.js";

const routes: [method: "get" | "post" | "patch" | "put" | "delete", path: string, handler: ApiHandler][] = [
  ["get", "/api/session", account.current], ["post", "/api/session", account.login], ["delete", "/api/session", account.logout],
  ["post", "/api/codes", account.sendCode], ["post", "/api/session/sms", account.smsLogin], ["post", "/api/registrations/verify", account.verifyRegistration], ["post", "/api/registrations", account.register],
  ["get", "/api/flights", flights.search], ["get", "/api/flights/fares", flights.fares], ["get", "/api/flights/:id", flights.get],
  ["post", "/api/orders", orders.create], ["get", "/api/orders", orders.list], ["get", "/api/orders/:number", orders.get], ["post", "/api/orders/:number/pay", orders.pay], ["post", "/api/orders/:number/cancel", orders.cancel],
  ["get", "/api/info/:kind", info.list], ["post", "/api/info/:kind", info.create], ["put", "/api/info/:kind/:id", info.update], ["post", "/api/info/:kind/delete", info.remove],
  ["get", "/api/profile", profile.get], ["put", "/api/profile", profile.update], ["post", "/api/profile/password", profile.changePassword],
  ["post", "/api/profile/phone/verify", profile.verifyPhoneChange], ["post", "/api/profile/email/code", profile.sendEmailCode], ["post", "/api/profile/email/verify", profile.verifyEmailChange],
  ["get", "/api/status", services.status], ["get", "/api/status/history", services.history], ["delete", "/api/status/history", services.clearHistory], ["get", "/api/vouchers", services.vouchers],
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
