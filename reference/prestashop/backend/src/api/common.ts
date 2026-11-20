import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { currentUser } from "./auth.js";

export type Handler = (request: ApiRequest, connection: Database.Database) => Promise<ApiResponse>;
export const ok = (body: unknown, status = 200): ApiResponse => ({ status, body });
export const fail = (status: number, error: string): ApiResponse => ({ status, body: { error } });
export const text = (value: unknown) => (typeof value === "string" ? value : "");
export const customer = (request: ApiRequest, connection: Database.Database) => currentUser(request, connection);

type Combination = { id: number; size: string; color: string; price: number; regularPrice: number; stock: number };
export function combinations(connection: Database.Database, productId: number): Combination[] {
  return connection.prepare('SELECT "id", "size", "color", "price", "regular_price" AS "regularPrice", "stock" FROM "Combination" WHERE "product_id" = ? ORDER BY "id"').all(productId) as Combination[];
}

// Listing shape: default combination price, stock across combinations, and the facet values filters use.
export function product(connection: Database.Database, row: Record<string, unknown>) {
  const combos = combinations(connection, row.id as number);
  const first = combos[0];
  return { id: row.id, name: row.name, category: row.category, brand: row.brand, composition: row.composition, reference: row.reference, description: row.description,
    features: row.features, position: row.position, popular: row.popular === 1, price: first.price, regularPrice: first.regularPrice,
    inStock: combos.some(combo => combo.stock > 0), sizes: [...new Set(combos.map(combo => combo.size))], colors: [...new Set(combos.map(combo => combo.color))], combinations: combos };
}

// Carts belong to the browser (cookie), so each visitor starts empty and keeps the cart across sign-in.
export const CART_COOKIE = "ps_cart";
export function cartToken(request: ApiRequest): string | undefined {
  for (const part of (request.headers.cookie ?? "").split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === CART_COOKIE) return decodeURIComponent(rest.join("="));
  }
}

export function cart(connection: Database.Database, token: string | undefined) {
  const items = token ? connection.prepare(`SELECT "CartItem"."id", "CartItem"."quantity", "Combination"."id" AS "combinationId", "Combination"."size", "Combination"."color",
      "Combination"."price", "Combination"."regular_price" AS "regularPrice", "Combination"."stock", "Product"."id" AS "productId", "Product"."name"
    FROM "CartItem" JOIN "Combination" ON "Combination"."id" = "CartItem"."combination_id" JOIN "Product" ON "Product"."id" = "Combination"."product_id"
    WHERE "CartItem"."cart" = ? ORDER BY "CartItem"."id"`).all(token) as { quantity: number; price: number; regularPrice: number }[] : [];
  const subtotal = items.reduce((sum, item) => sum + item.price * item.quantity, 0);
  const discount = items.reduce((sum, item) => sum + Math.max(0, item.regularPrice - item.price) * item.quantity, 0);
  const shipping = items.length ? 5 : 0;
  return { items: items.map(item => ({ ...item, subtotal: item.price * item.quantity })), count: items.reduce((sum, item) => sum + item.quantity, 0), subtotal, discount, shipping, total: subtotal + shipping };
}
