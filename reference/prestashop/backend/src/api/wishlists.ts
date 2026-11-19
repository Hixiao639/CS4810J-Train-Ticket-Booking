import type Database from "better-sqlite3";
import { customer, fail, ok, product, text, type Handler } from "./common.js";

const own = (connection: Database.Database, id: number, customerId: number) => connection.prepare('SELECT "id", "name" FROM "Wishlist" WHERE "id" = ? AND "customer_id" = ?').get(id, customerId) as { id: number; name: string } | undefined;

export const list: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  return ok({ wishlists: connection.prepare('SELECT "id", "name", (SELECT COUNT(*) FROM "WishlistItem" WHERE "wishlist_id" = "Wishlist"."id") AS "count" FROM "Wishlist" WHERE "customer_id" = ? ORDER BY "id"').all(user.id) });
};

export const create: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  const name = text(request.body.name).trim();
  if (!name) return fail(422, "Name is required.");
  return ok({ wishlist: { id: Number(connection.prepare('INSERT INTO "Wishlist" ("customer_id", "name") VALUES (?, ?)').run(user.id, name).lastInsertRowid), name } }, 201);
};

export const get: Handler = async (request, connection) => {
  const user = customer(request, connection);
  const wishlist = user && own(connection, Number(request.params.id), user.id);
  if (!wishlist) return fail(404, "Wishlist not found");
  const rows = connection.prepare('SELECT "Product".* FROM "WishlistItem" JOIN "Product" ON "Product"."id" = "WishlistItem"."product_id" WHERE "wishlist_id" = ?').all(wishlist.id) as Record<string, unknown>[];
  return ok({ wishlist: { ...wishlist, products: rows.map(row => product(connection, row)) } });
};

export const rename: Handler = async (request, connection) => {
  const user = customer(request, connection);
  const wishlist = user && own(connection, Number(request.params.id), user.id);
  if (!wishlist) return fail(404, "Wishlist not found");
  const name = text(request.body.name).trim();
  if (!name) return fail(422, "Name is required.");
  connection.prepare('UPDATE "Wishlist" SET "name" = ? WHERE "id" = ?').run(name, wishlist.id);
  return ok({ wishlist: { id: wishlist.id, name } });
};

export const remove: Handler = async (request, connection) => {
  const user = customer(request, connection);
  const wishlist = user && own(connection, Number(request.params.id), user.id);
  if (!wishlist) return fail(404, "Wishlist not found");
  connection.prepare('DELETE FROM "Wishlist" WHERE "id" = ?').run(wishlist.id);
  return ok({ deleted: wishlist.id });
};

export const removeItem: Handler = async (request, connection) => {
  const user = customer(request, connection);
  const wishlist = user && own(connection, Number(request.params.id), user.id);
  if (!wishlist) return fail(404, "Wishlist not found");
  connection.prepare('DELETE FROM "WishlistItem" WHERE "wishlist_id" = ? AND "product_id" = ?').run(wishlist.id, Number(request.params.productId));
  return ok({ removed: true });
};
