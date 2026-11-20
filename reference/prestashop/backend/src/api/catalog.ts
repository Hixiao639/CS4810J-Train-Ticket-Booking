import { combinations, fail, ok, product, text, type Handler } from "./common.js";

export const list: Handler = async (_request, connection) =>
  ok({ products: (connection.prepare('SELECT * FROM "Product" ORDER BY "position", "id"').all() as Record<string, unknown>[]).map(row => product(connection, row)) });

export const get: Handler = async (request, connection) => {
  const row = connection.prepare('SELECT * FROM "Product" WHERE "id" = ?').get(Number(request.params.id)) as Record<string, unknown> | undefined;
  if (!row) return fail(404, "Product not found");
  const reviews = connection.prepare('SELECT "author", "title", "body", "rating" FROM "Review" WHERE "product_id" = ?').all(row.id) as { rating: number }[];
  const related = connection.prepare('SELECT "id", "name" FROM "Product" WHERE "category" = ? AND "id" != ? ORDER BY "position" LIMIT 6').all(row.category, row.id);
  return ok({ product: { ...product(connection, row), reviews, averageRating: reviews.length ? reviews.reduce((sum, review) => sum + review.rating, 0) / reviews.length : null, related } });
};

export const search: Handler = async (request, connection) => {
  const terms = text(request.query.q).trim().toLowerCase().split(/\s+/).filter(Boolean);
  const rows = (connection.prepare('SELECT * FROM "Product" ORDER BY "position", "id"').all() as Record<string, unknown>[])
    .filter(row => terms.length && terms.every(term => `${row.name} ${row.description}`.toLowerCase().includes(term)));
  return ok({ products: rows.map(row => product(connection, row)) });
};

export { combinations };
