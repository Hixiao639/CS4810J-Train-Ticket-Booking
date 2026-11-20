import { fail, ok, text, type Handler } from "./common.js";

const city = (value: unknown) => text(value).replace(/\s*\([A-Z]{3}\)$/, "");
type Flight = { id: number; number: string; origin: string; destination: string; date: string; airline: string; stops: string; fare: number; taxes: number; departure: string; arrival: string; on_time: number };

export const search: Handler = async (request, connection) => {
  const origin = city(request.query.origin), destination = city(request.query.destination), date = text(request.query.date);
  if (!origin || !destination) return fail(422, "Enter origin and destination");
  if (origin.toLowerCase() === destination.toLowerCase()) return fail(422, "Origin and destination cannot be the same");
  const flights = connection.prepare('SELECT * FROM "Flight" WHERE lower("origin") = lower(?) AND lower("destination") = lower(?) AND "date" = ? ORDER BY "id"').all(origin, destination, date) as Flight[];
  return ok({ flights: flights.map(flight => ({ ...flight, onTime: flight.on_time })) });
};

// Published calendar fares for the route (DATA-FLIGHTS calendar_fare); other dates have no fare.
const CALENDAR: Record<string, Record<string, number>> = { "chengdu|guangzhou": { "2026-07-21": 460, "2026-07-22": 320 } };
export const fares: Handler = async (request) => {
  const origin = city(request.query.origin) || "Chengdu", destination = city(request.query.destination) || "Guangzhou";
  return ok({ fares: CALENDAR[`${origin.toLowerCase()}|${destination.toLowerCase()}`] ?? {} });
};

export const get: Handler = async (request, connection) => {
  const flight = connection.prepare('SELECT * FROM "Flight" WHERE "id" = ?').get(Number(request.params.id)) as Flight | undefined;
  return flight ? ok({ flight: { ...flight, onTime: flight.on_time } }) : fail(404, "Flight not found");
};
