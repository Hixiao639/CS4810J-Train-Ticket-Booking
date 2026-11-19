import type Database from "better-sqlite3";
import { fail, ok, text, validResidentId, viewer, type Handler } from "./common.js";

type Order = { id: number; number: string; user_id: number | null; flight: string; origin: string; destination: string; date: string; total: number; status: string; deadline: string | null; passengers: string; extras: string; contact: string };
const shape = (order: Order) => ({ number: order.number, flight: order.flight, origin: order.origin, destination: order.destination, date: order.date, total: order.total,
  status: order.status, deadline: order.deadline, passengers: JSON.parse(order.passengers), extras: JSON.parse(order.extras), contact: order.contact });
const find = (connection: Database.Database, number: string) => connection.prepare('SELECT * FROM "Orders" WHERE "number" = ?').get(number) as Order | undefined;
const EXTRAS: Record<string, [string, number]> = { insurance: ["Combo insurance", 40], baggage: ["Extra 10 kg", 60], dropoff: ["Airport drop-off", 42], lounge: ["Tianfu T2 lounge", 80] };

// Prices are recomputed from the flight; the client's total is never trusted.
export const create: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const flight = connection.prepare('SELECT * FROM "Flight" WHERE "id" = ?').get(Number(request.body.flightId)) as { number: string; origin: string; destination: string; date: string; fare: number; taxes: number } | undefined;
  if (!flight) return fail(404, "Flight not found");
  const passengers = Array.isArray(request.body.passengers) ? request.body.passengers as { name: string; id: string }[] : [];
  if (!passengers.length) return fail(422, "Add at least one passenger");
  for (const passenger of passengers) {
    if (!text(passenger.name)) return fail(422, "Enter a full name");
    if (!validResidentId(text(passenger.id))) return fail(422, "Enter a valid ID number");
  }
  if (!/^1\d{10}$/.test(text(request.body.contact))) return fail(422, "Enter a valid mobile number");
  if (request.body.agree !== true) return fail(422, "Agree to the booking terms first");
  const extras = (Array.isArray(request.body.extras) ? request.body.extras as string[] : []).filter(key => key in EXTRAS);
  const total = passengers.length * (flight.fare + flight.taxes) + extras.reduce((sum, key) => sum + EXTRAS[key][1], 0);
  const now = Number(request.body.clientNow) || Date.parse("2026-07-19T00:00:00Z");
  const sequence = (connection.prepare('SELECT COUNT(*) AS "count" FROM "Orders"').get() as { count: number }).count + 1;
  const number = `CTRIP${flight.date.replace(/-/g, "")}${String(100 + sequence).padStart(3, "0")}${Math.floor(now / 1000) % 1000}`;
  connection.prepare('INSERT INTO "Orders" ("number", "user_id", "flight", "origin", "destination", "date", "total", "status", "deadline", "passengers", "extras", "contact") VALUES (?, ?, ?, ?, ?, ?, ?, \'Pending payment\', ?, ?, ?, ?)')
    .run(number, user?.id ?? null, flight.number, flight.origin, flight.destination, flight.date, total, new Date(now + 30 * 60 * 1000).toISOString(),
      JSON.stringify(passengers.map(passenger => passenger.name)), JSON.stringify(extras.map(key => EXTRAS[key][0])), text(request.body.contact));
  return ok({ order: shape(find(connection, number)!) }, 201);
};

export const list: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const number = text(request.query.number);
  const rows = (number ? connection.prepare('SELECT * FROM "Orders" WHERE "user_id" = ? AND "number" = ?').all(user.id, number) : connection.prepare('SELECT * FROM "Orders" WHERE "user_id" = ? ORDER BY "id"').all(user.id)) as Order[];
  return ok({ orders: rows.map(shape) });
};

// Anonymous bookings are reachable by number from the payment page that created them.
function visible(request: Parameters<Handler>[0], connection: Database.Database, number: string) {
  const order = find(connection, number), user = viewer(request, connection);
  if (!order || (order.user_id !== null && order.user_id !== user?.id)) return undefined;
  return order;
}

export const get: Handler = async (request, connection) => {
  const order = visible(request, connection, text(request.params.number));
  return order ? ok({ order: shape(order) }) : fail(404, "Order not found");
};

export const pay: Handler = async (request, connection) => {
  const order = visible(request, connection, text(request.params.number));
  if (!order) return fail(404, "Order not found");
  if (order.status !== "Pending payment") return fail(409, "This order cannot be paid");
  if (!["Alipay", "WeChat Pay", "Bank card"].includes(text(request.body.method))) return fail(422, "Choose a payment method");
  connection.prepare('UPDATE "Orders" SET "status" = \'Not traveled\', "paid_at" = ?, "deadline" = NULL WHERE "id" = ?').run(new Date().toISOString(), order.id);
  return ok({ order: shape(find(connection, order.number)!) });
};

export const cancel: Handler = async (request, connection) => {
  const order = visible(request, connection, text(request.params.number));
  if (!order) return fail(404, "Order not found");
  if (order.status !== "Pending payment") return fail(409, "Only unpaid orders can be cancelled");
  connection.prepare('UPDATE "Orders" SET "status" = \'Closed\', "deadline" = NULL WHERE "id" = ?').run(order.id);
  return ok({ order: shape(find(connection, order.number)!) });
};
