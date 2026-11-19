import type { Express, Request, Response, NextFunction } from "express";
import type Database from "better-sqlite3";
import type { ApiHandler } from "./types.js";
import * as account from "./account.js";
import * as catalog from "./catalog.js";
import * as cart from "./cart.js";
import * as addresses from "./addresses.js";
import * as orders from "./orders.js";
import * as wishlists from "./wishlists.js";

const routes: [method: "get" | "post" | "patch" | "put" | "delete", path: string, handler: ApiHandler][] = [
  ["get", "/api/session", account.current], ["post", "/api/session", account.login], ["delete", "/api/session", account.logout],
  ["post", "/api/customers", account.register], ["put", "/api/customers/me", account.update], ["post", "/api/password-reset", account.resetPassword],
  ["get", "/api/products", catalog.list], ["get", "/api/products/:id", catalog.get], ["get", "/api/search", catalog.search],
  ["get", "/api/cart", cart.get], ["post", "/api/cart/items", cart.add], ["patch", "/api/cart/items/:id", cart.update], ["delete", "/api/cart/items/:id", cart.remove],
  ["get", "/api/addresses", addresses.list], ["post", "/api/addresses", addresses.create], ["put", "/api/addresses/:id", addresses.update], ["delete", "/api/addresses/:id", addresses.remove],
  ["get", "/api/orders", orders.list], ["post", "/api/orders", orders.place], ["get", "/api/orders/:reference", orders.get],
  ["post", "/api/orders/:reference/reorder", orders.reorder], ["get", "/api/orders/:reference/invoice", orders.invoice],
  ["get", "/api/wishlists", wishlists.list], ["post", "/api/wishlists", wishlists.create], ["get", "/api/wishlists/:id", wishlists.get],
  ["put", "/api/wishlists/:id", wishlists.rename], ["delete", "/api/wishlists/:id", wishlists.remove], ["delete", "/api/wishlists/:id/products/:productId", wishlists.removeItem],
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
        // Binary documents (the invoice PDF) are sent as-is; everything else is JSON.
        if (typeof result.body === "string" && result.headers?.["Content-Type"]) res.status(result.status).send(Buffer.from(result.body, "latin1"));
        else res.status(result.status).json(result.body);
      } catch (error) { next(error); }
    });
  }
}
