import { randomBytes } from "node:crypto";
import { cart, CART_COOKIE, cartToken, fail, ok, type Handler } from "./common.js";

export const get: Handler = async (request, connection) => ok({ cart: cart(connection, cartToken(request)) });

// Adds a combination; quantities beyond the combination's stock are rejected without changing the cart.
export const add: Handler = async (request, connection) => {
  const quantity = Math.floor(Number(request.body.quantity ?? 1));
  if (!Number.isFinite(quantity) || quantity < 1) return fail(422, "Invalid quantity.");
  const combo = request.body.combinationId != null
    ? connection.prepare('SELECT * FROM "Combination" WHERE "id" = ?').get(Number(request.body.combinationId))
    : connection.prepare('SELECT * FROM "Combination" WHERE "product_id" = ? ORDER BY "id" LIMIT 1').get(Number(request.body.productId));
  const combination = combo as { id: number; stock: number } | undefined;
  if (!combination) return fail(404, "This combination is not available.");
  let token = cartToken(request);
  const headers: Record<string, string> = {};
  if (!token || !connection.prepare('SELECT 1 FROM "Cart" WHERE "token" = ?').get(token)) {
    token = randomBytes(16).toString("hex");
    connection.prepare('INSERT INTO "Cart" ("token") VALUES (?)').run(token);
    headers["Set-Cookie"] = `${CART_COOKIE}=${token}; Path=/; SameSite=Lax`;
  }
  const existing = connection.prepare('SELECT "id", "quantity" FROM "CartItem" WHERE "cart" = ? AND "combination_id" = ?').get(token, combination.id) as { id: number; quantity: number } | undefined;
  if ((existing?.quantity ?? 0) + quantity > combination.stock) return { status: 409, body: { error: "There are not enough products in stock for this quantity." }, headers };
  if (existing) connection.prepare('UPDATE "CartItem" SET "quantity" = ? WHERE "id" = ?').run(existing.quantity + quantity, existing.id);
  else connection.prepare('INSERT INTO "CartItem" ("cart", "combination_id", "quantity") VALUES (?, ?, ?)').run(token, combination.id, quantity);
  return { status: 201, body: { cart: cart(connection, token) }, headers };
};

export const update: Handler = async (request, connection) => {
  const token = cartToken(request), id = Number(request.params.id), quantity = Math.floor(Number(request.body.quantity));
  const item = connection.prepare('SELECT "CartItem"."id", "Combination"."stock" FROM "CartItem" JOIN "Combination" ON "Combination"."id" = "CartItem"."combination_id" WHERE "CartItem"."id" = ? AND "cart" = ?').get(id, token ?? "") as { stock: number } | undefined;
  if (!item) return fail(404, "Cart item not found");
  if (!Number.isFinite(quantity) || quantity < 1) return fail(422, "Invalid quantity.");
  if (quantity > item.stock) return fail(409, "There are not enough products in stock for this quantity.");
  connection.prepare('UPDATE "CartItem" SET "quantity" = ? WHERE "id" = ?').run(quantity, id);
  return ok({ cart: cart(connection, token) });
};

export const remove: Handler = async (request, connection) => {
  const token = cartToken(request);
  connection.prepare('DELETE FROM "CartItem" WHERE "id" = ? AND "cart" = ?').run(Number(request.params.id), token ?? "");
  return ok({ cart: cart(connection, token) });
};
