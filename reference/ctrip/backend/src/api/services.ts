import { fail, ok, text, viewer, type Handler } from "./common.js";

type Status = { number: string; date: string; origin: string; destination: string; airline: string; departure: string; arrival: string; status: string; check_in: string; gate: string; carousel: string };
const shape = (row: Status) => ({ number: row.number, date: row.date, origin: row.origin, destination: row.destination, airline: row.airline, departure: row.departure,
  arrival: row.arrival, status: row.status, checkIn: row.check_in, gate: row.gate, carousel: row.carousel });

// Flight status by number or by route; signed-in queries are remembered per account.
export const status: Handler = async (request, connection) => {
  const mode = text(request.query.mode) === "route" ? "route" : "number", date = text(request.query.date);
  let rows: Status[];
  let label: string;
  if (mode === "number") {
    const number = text(request.query.number).toUpperCase();
    if (!number) return fail(422, "Enter a flight number");
    rows = connection.prepare('SELECT * FROM "StatusRecord" WHERE "number" = ? AND (? = \'\' OR "date" = ?)').all(number, date, date) as Status[];
    label = number;
  } else {
    const origin = text(request.query.origin), destination = text(request.query.destination);
    if (!origin || !destination) return fail(422, "Enter origin and destination");
    rows = connection.prepare('SELECT * FROM "StatusRecord" WHERE lower("origin") = lower(?) AND lower("destination") = lower(?) AND (? = \'\' OR "date" = ?)').all(origin, destination, date, date) as Status[];
    label = `${origin} - ${destination}`;
  }
  const user = viewer(request, connection);
  if (user) connection.prepare('INSERT INTO "StatusHistory" ("user_id", "label", "query") VALUES (?, ?, ?) ON CONFLICT ("user_id", "label") DO UPDATE SET "query" = excluded."query"')
    .run(user.id, label, JSON.stringify({ mode, number: text(request.query.number).toUpperCase(), origin: text(request.query.origin), destination: text(request.query.destination), date }));
  return ok({ results: rows.map(shape) });
};

export const history: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return ok({ history: [] });
  const rows = connection.prepare('SELECT "label", "query" FROM "StatusHistory" WHERE "user_id" = ? ORDER BY "id" DESC').all(user.id) as { label: string; query: string }[];
  return ok({ history: rows.map(row => ({ label: row.label, query: JSON.parse(row.query) })) });
};

export const clearHistory: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (user) connection.prepare('DELETE FROM "StatusHistory" WHERE "user_id" = ?').run(user.id);
  return ok({ cleared: true });
};

// Pending vouchers default to the last 30 days; "past year" widens to 365 days before the benchmark date.
export const vouchers: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const today = Date.parse("2026-07-19T00:00:00Z"), days = text(request.query.range) === "year" ? 365 : 30;
  const rows = connection.prepare('SELECT "order_number" AS "order", "date", "status" FROM "Voucher" WHERE "user_id" = ? ORDER BY "date" DESC').all(user.id) as { order: string; date: string; status: string }[];
  return ok({ vouchers: rows.filter(row => row.status !== "Pending" || today - Date.parse(`${row.date}T00:00:00Z`) <= days * 86400000) });
};
