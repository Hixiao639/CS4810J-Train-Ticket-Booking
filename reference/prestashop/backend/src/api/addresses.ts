import type Database from "better-sqlite3";
import { customer, fail, ok, text, type Handler } from "./common.js";

const FIELDS = ["alias", "firstName", "lastName", "address", "postalCode", "city", "country", "phone"] as const;
const COLUMNS: Record<string, string> = { alias: "alias", firstName: "first_name", lastName: "last_name", address: "address", postalCode: "postal_code", city: "city", country: "country", phone: "phone" };
const select = 'SELECT "id", "alias", "first_name" AS "firstName", "last_name" AS "lastName", "address", "postal_code" AS "postalCode", "city", "country", "phone" FROM "Address"';
export const listFor = (connection: Database.Database, customerId: number) => connection.prepare(`${select} WHERE "customer_id" = ? ORDER BY "id"`).all(customerId);

function values(body: Record<string, unknown>) {
  const result = Object.fromEntries(FIELDS.map(field => [field, text(body[field]).trim()])) as Record<string, string>;
  const missing = FIELDS.filter(field => !result[field]);
  return { result, missing };
}

export const list: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  return ok({ addresses: listFor(connection, user.id) });
};

// Aliases are unique per customer: saving a new address under an existing alias replaces it.
export const create: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  const { result, missing } = values(request.body);
  if (missing.length) return fail(422, `Required fields: ${missing.join(", ")}`);
  connection.prepare(`INSERT INTO "Address" ("customer_id", ${FIELDS.map(field => `"${COLUMNS[field]}"`).join(", ")}) VALUES (?, ${FIELDS.map(() => "?").join(", ")})
    ON CONFLICT ("customer_id", "alias") DO UPDATE SET ${FIELDS.filter(field => field !== "alias").map(field => `"${COLUMNS[field]}" = excluded."${COLUMNS[field]}"`).join(", ")}`)
    .run(user.id, ...FIELDS.map(field => result[field]));
  return ok({ address: connection.prepare(`${select} WHERE "customer_id" = ? AND "alias" = ?`).get(user.id, result.alias) }, 201);
};

export const update: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  const id = Number(request.params.id);
  if (!connection.prepare('SELECT 1 FROM "Address" WHERE "id" = ? AND "customer_id" = ?').get(id, user.id)) return fail(404, "Address not found");
  const { result, missing } = values(request.body);
  if (missing.length) return fail(422, `Required fields: ${missing.join(", ")}`);
  connection.prepare(`UPDATE "Address" SET ${FIELDS.map(field => `"${COLUMNS[field]}" = ?`).join(", ")} WHERE "id" = ?`).run(...FIELDS.map(field => result[field]), id);
  return ok({ address: connection.prepare(`${select} WHERE "id" = ?`).get(id) });
};

export const remove: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  connection.prepare('DELETE FROM "Address" WHERE "id" = ? AND "customer_id" = ?').run(Number(request.params.id), user.id);
  return ok({ deleted: true });
};
