import type Database from "better-sqlite3";
import { fail, ok, text, TODAY, viewer, type Handler } from "./common.js";
import { shapeTrain } from "./trains.js";

type Passenger = { name: string; passport: string; seat: string; type: string; price: number };
type Row = { id: number; user_id: number; train_id: number; passengers: string; total: number; status: string; booked_on: string; deadline: number | null };
const LOCK_MS = 20 * 60 * 1000;

function shape(connection: Database.Database, row: Row) {
  const train = shapeTrain(connection.prepare('SELECT * FROM "Train" WHERE "id" = ?').get(row.train_id) as never);
  const deadline = row.status === "Unpaid" && row.deadline ? row.deadline : null;
  return { id: row.id, train, passengers: JSON.parse(row.passengers) as Passenger[], total: row.total, status: row.status, bookedOn: row.booked_on,
    remaining: deadline ? Math.max(0, Math.floor((deadline - Date.now()) / 1000)) : null };
}
const own = (connection: Database.Database, id: number, userId: number) => connection.prepare('SELECT * FROM "Orders" WHERE "id" = ? AND "user_id" = ?').get(id, userId) as Row | undefined;

// Seats are priced from the train; a class with no remaining tickets is rejected. A new order for the same
// train replaces the account's earlier orders on it (one ticket per passenger and service).
export const create: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const row = connection.prepare('SELECT * FROM "Train" WHERE "id" = ?').get(Number(request.body.trainId));
  if (!row) return fail(404, "Train not found");
  const train = shapeTrain(row as never);
  const selected = Array.isArray(request.body.passengers) ? request.body.passengers as { name: string; passport: string; seat: string; type: string }[] : [];
  if (!selected.length) return fail(422, "Please select at least one passenger.");
  const passengers: Passenger[] = [];
  for (const passenger of selected) {
    const seat = train.seats[passenger.seat];
    if (!seat || seat[1] === 0) return fail(409, "Sorry, there are no tickets available for the selected ticket class.");
    passengers.push({ name: text(passenger.name), passport: text(passenger.passport), seat: passenger.seat, type: passenger.type === "Child" ? "Child" : "Adult", price: seat[0] });
  }
  const total = passengers.reduce((sum, passenger) => sum + passenger.price, 0);
  const id = connection.transaction(() => {
    connection.prepare('DELETE FROM "Orders" WHERE "user_id" = ? AND "train_id" = ? AND "status" != \'completed\'').run(user.id, train.id);
    return Number(connection.prepare('INSERT INTO "Orders" ("user_id", "train_id", "passengers", "total", "status", "booked_on", "deadline") VALUES (?, ?, ?, ?, \'Unpaid\', ?, ?)')
      .run(user.id, train.id, JSON.stringify(passengers), total, TODAY, Date.now() + LOCK_MS).lastInsertRowid);
  })();
  return ok({ order: shape(connection, own(connection, id, user.id)!) }, 201);
};

export const get: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  const row = user && own(connection, Number(request.params.id), user.id);
  return row ? ok({ order: shape(connection, row) }) : fail(404, "Order not found");
};

// Categories: Uncompleted = unpaid or cancelled; Upcoming = paid; History = completed or refunded.
const CATEGORY: Record<string, string[]> = { uncompleted: ["Unpaid", "Cancelled"], upcoming: ["Paid"], history: ["completed", "refunded"] };
export const list: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const statuses = CATEGORY[text(request.query.category)] ?? CATEGORY.uncompleted;
  const keyword = text(request.query.keyword), start = text(request.query.start), end = text(request.query.end), mode = text(request.query.mode);
  if (keyword && !/[A-Za-z0-9一-鿿]/.test(keyword)) return fail(422, "Please enter a valid search condition.");
  const rows = (connection.prepare('SELECT * FROM "Orders" WHERE "user_id" = ? ORDER BY "id" DESC').all(user.id) as Row[]).filter(row => statuses.includes(row.status)).map(row => shape(connection, row));
  const result = rows.filter(order => {
    const date = mode === "booking" ? order.bookedOn : order.train.date;
    if (start && date < start) return false;
    if (end && date > end) return false;
    if (keyword) {
      const haystack = [String(order.id), order.train.number, ...order.passengers.map(passenger => passenger.name)].join(" ").toLowerCase();
      if (!haystack.includes(keyword.toLowerCase())) return false;
    }
    return true;
  });
  return ok({ orders: result });
};

function transition(from: string, to: string, check?: (row: Row) => string): Handler {
  return async (request, connection) => {
    const user = viewer(request, connection);
    const row = user && own(connection, Number(request.params.id), user.id);
    if (!row) return fail(404, "Order not found");
    if (row.status !== from) return fail(409, `This order is ${row.status.toLowerCase()}.`);
    const problem = check?.(row);
    if (problem) return fail(409, problem);
    connection.prepare('UPDATE "Orders" SET "status" = ? WHERE "id" = ?').run(to, row.id);
    return ok({ order: shape(connection, own(connection, row.id, user.id)!) });
  };
}

export const pay = transition("Unpaid", "Paid", row => (row.deadline && row.deadline < Date.now() ? "The payment time has expired." : ""));
export const cancel = transition("Unpaid", "Cancelled");
export const refund = transition("Paid", "refunded");
