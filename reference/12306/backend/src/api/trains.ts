import { fail, ok, text, type Handler } from "./common.js";

export const CITIES = ["Shanghai", "Beijing", "Yancheng", "Lhasa"];
type Seats = Record<string, [number, number | "Enough"]>;
type Row = { id: number; number: string; date: string; from_city: string; to_city: string; from_station: string; to_station: string; departure: string; arrival: string; duration: number; seats: string; refund_deadline: string | null };
export const shapeTrain = (row: Row) => ({ id: row.id, number: row.number, date: row.date, fromCity: row.from_city, toCity: row.to_city, fromStation: row.from_station,
  toStation: row.to_station, departure: row.departure, arrival: row.arrival, duration: row.duration, seats: JSON.parse(row.seats) as Seats, refundDeadline: row.refund_deadline });

export const search: Handler = async (request, connection) => {
  const from = text(request.query.from), to = text(request.query.to), date = text(request.query.date);
  if (date < "2026-07-21" || date > "2026-08-04") return fail(422, "Please choose a departure date from 2026-07-21 through 2026-08-04.");
  if (!CITIES.includes(from)) return fail(422, "Please enter a valid departure place.");
  if (!CITIES.includes(to)) return fail(422, "Please enter a valid arrival place.");
  const trains = (connection.prepare('SELECT * FROM "Train" WHERE "from_city" = ? AND "to_city" = ? AND "date" = ? ORDER BY "departure"').all(from, to, date) as Row[]).map(shapeTrain);
  // Transfer plans qualify only with at least 30 minutes between segments; at most ten, shortest first.
  const plans = (connection.prepare('SELECT "id", "data" FROM "Plan" WHERE "from_city" = ? AND "to_city" = ? AND "date" = ?').all(from, to, date) as { id: number; data: string }[])
    .map(row => ({ id: row.id, ...JSON.parse(row.data) as { wait: number; total: number } })).filter(plan => plan.wait >= 30).sort((a, b) => a.total - b.total).slice(0, 10);
  return ok({ trains, plans: trains.length ? [] : plans });
};

export const get: Handler = async (request, connection) => {
  const row = connection.prepare('SELECT * FROM "Train" WHERE "id" = ?').get(Number(request.params.id)) as Row | undefined;
  return row ? ok({ train: shapeTrain(row) }) : fail(404, "Train not found");
};
