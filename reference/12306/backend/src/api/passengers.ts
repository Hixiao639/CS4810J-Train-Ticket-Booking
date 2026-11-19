import { EMAIL, fail, MOBILE, ok, text, viewer, type Handler } from "./common.js";

const FIELDS = ["nationality", "name", "passport", "expiration", "birth", "gender", "email", "mobile", "passengerType"];

// The holder row comes first and is not deletable; frequent passengers follow.
export const list: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const holder = connection.prepare('SELECT "username" AS "name", "passport", "mobile", "nationality" FROM "User" WHERE "id" = ?').get(user.id) as Record<string, string>;
  const rows = connection.prepare('SELECT "id", "name", "passport", "mobile", "nationality", "passenger_type" AS "passengerType" FROM "Passenger" WHERE "user_id" = ? ORDER BY "id"').all(user.id);
  return ok({ passengers: [{ ...holder, id: 0, holder: true, idType: "Foreign passport", passengerType: "Adult" }, ...rows.map(row => ({ ...(row as object), holder: false, idType: "Foreign passport" }))] });
};

// Adding the same name and passport again is idempotent; the same passport under another name is a duplicate.
export const create: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const body = Object.fromEntries(FIELDS.map(key => [key, text(request.body[key])]));
  if (FIELDS.some(key => !body[key] || body[key] === "Please select")) return fail(422, "Please fill in all required fields.");
  const holderPassport = (connection.prepare('SELECT "passport" FROM "User" WHERE "id" = ?').get(user.id) as { passport: string }).passport;
  const existing = connection.prepare('SELECT "id", "name" FROM "Passenger" WHERE "user_id" = ? AND "passport" = ?').get(user.id, body.passport) as { id: number; name: string } | undefined;
  if (holderPassport === body.passport || (existing && existing.name !== body.name)) return fail(409, "Passport number already exists.");
  if (!EMAIL.test(body.email)) return fail(422, "Invalid email address format.");
  if (!MOBILE.test(body.mobile)) return fail(422, "Invalid mobile number format.");
  if (existing) return ok({ passenger: { id: existing.id } }, 201);
  const id = Number(connection.prepare('INSERT INTO "Passenger" ("user_id", "name", "passport", "nationality", "gender", "birth", "expiration", "email", "mobile", "passenger_type") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
    .run(user.id, body.name, body.passport, body.nationality, body.gender, body.birth, body.expiration, body.email, body.mobile, body.passengerType).lastInsertRowid);
  return ok({ passenger: { id } }, 201);
};

export const remove: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const ids = (Array.isArray(request.body.ids) ? request.body.ids : []).map(Number).filter(id => Number.isFinite(id) && id > 0);
  const statement = connection.prepare('DELETE FROM "Passenger" WHERE "id" = ? AND "user_id" = ?');
  connection.transaction(() => { for (const id of ids) statement.run(id, user.id); })();
  return ok({ deleted: ids.length });
};
