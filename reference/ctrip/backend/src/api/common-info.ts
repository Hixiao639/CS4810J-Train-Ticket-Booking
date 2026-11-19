import type Database from "better-sqlite3";
import { fail, maskId, ok, text, validResidentId, viewer, type Handler } from "./common.js";

// Four reusable-information kinds share list/search/create/update/delete behavior.
type Kind = { table: string; name: string; fields: Record<string, string>; validate: (body: Record<string, string>) => string; shape: (row: Record<string, unknown>) => Record<string, unknown> };
const KINDS: Record<string, Kind> = {
  travelers: { table: "Traveler", name: "name", fields: { name: "name", idNumber: "id_number" },
    validate: body => !body.name ? "Enter a full name" : !validResidentId(body.idNumber) ? "Enter a valid ID number" : "",
    shape: row => ({ id: row.id, name: row.name, idNumber: row.id_number, maskedId: maskId(String(row.id_number)) }) },
  addresses: { table: "Address", name: "recipient", fields: { name: "recipient", city: "city", district: "district", street: "street", mobile: "mobile" },
    validate: body => !body.name ? "Enter a recipient" : !body.city || !body.district || !body.street ? "Complete the address" : !/^1\d{10}$/.test(body.mobile) ? "Enter a valid mobile number" : "",
    shape: row => ({ id: row.id, name: row.recipient, city: row.city, district: row.district, street: row.street, mobile: row.mobile }) },
  contacts: { table: "Contact", name: "name", fields: { name: "name", mobile: "mobile", email: "email", isDefault: "is_default" },
    validate: body => !body.name ? "Enter a contact name" : !/^1\d{10}$/.test(body.mobile) ? "Enter a valid mobile number" : "",
    shape: row => ({ id: row.id, name: row.name, mobile: row.mobile, email: row.email, isDefault: row.is_default === 1 }) },
  invoices: { table: "InvoiceTitle", name: "name", fields: { type: "type", name: "name", taxpayerId: "taxpayer_id", vat: "vat" },
    validate: body => !body.name ? "Enter an invoice title" : body.type === "Company" && !body.taxpayerId ? "Enter the taxpayer ID" : "",
    shape: row => ({ id: row.id, type: row.type, name: row.name, taxpayerId: row.taxpayer_id }) },
};

function kindOf(request: Parameters<Handler>[0]) { return KINDS[text(request.params.kind)]; }
function values(kind: Kind, body: Record<string, unknown>) {
  const result: Record<string, string> = {};
  for (const key of Object.keys(kind.fields)) {
    const value = body[key];
    result[key] = key === "isDefault" ? (value === true ? "1" : "0") : key === "vat" ? JSON.stringify(value ?? {}) : text(value);
  }
  return result;
}
const rows = (connection: Database.Database, kind: Kind, userId: number) => connection.prepare(`SELECT * FROM "${kind.table}" WHERE "user_id" = ? ORDER BY "id"`).all(userId) as Record<string, unknown>[];

export const list: Handler = async (request, connection) => {
  const user = viewer(request, connection), kind = kindOf(request);
  if (!user) return fail(401, "Log in first");
  if (!kind) return fail(404, "Unknown list");
  const query = text(request.query.q).toLowerCase();
  const items = rows(connection, kind, user.id).filter(row => !query || String(row[kind.name]).toLowerCase().includes(query));
  return ok({ items: items.map(kind.shape) });
};

export const create: Handler = async (request, connection) => {
  const user = viewer(request, connection), kind = kindOf(request);
  if (!user) return fail(401, "Log in first");
  if (!kind) return fail(404, "Unknown list");
  const body = values(kind, request.body), problem = kind.validate(body);
  if (problem) return fail(422, problem);
  const columns = Object.values(kind.fields);
  if (kind.table === "Contact" && body.isDefault === "1") connection.prepare('UPDATE "Contact" SET "is_default" = 0 WHERE "user_id" = ?').run(user.id);
  const id = Number(connection.prepare(`INSERT INTO "${kind.table}" ("user_id", ${columns.map(column => `"${column}"`).join(", ")}) VALUES (?, ${columns.map(() => "?").join(", ")})`)
    .run(user.id, ...Object.keys(kind.fields).map(key => body[key])).lastInsertRowid);
  return ok({ item: kind.shape(connection.prepare(`SELECT * FROM "${kind.table}" WHERE "id" = ?`).get(id) as Record<string, unknown>) }, 201);
};

export const update: Handler = async (request, connection) => {
  const user = viewer(request, connection), kind = kindOf(request), id = Number(request.params.id);
  if (!user) return fail(401, "Log in first");
  if (!kind || !connection.prepare(`SELECT 1 FROM "${kind.table}" WHERE "id" = ? AND "user_id" = ?`).get(id, user.id)) return fail(404, "Record not found");
  const body = values(kind, request.body), problem = kind.validate(body);
  if (problem) return fail(422, problem);
  connection.prepare(`UPDATE "${kind.table}" SET ${Object.values(kind.fields).map(column => `"${column}" = ?`).join(", ")} WHERE "id" = ?`).run(...Object.keys(kind.fields).map(key => body[key]), id);
  return ok({ item: kind.shape(connection.prepare(`SELECT * FROM "${kind.table}" WHERE "id" = ?`).get(id) as Record<string, unknown>) });
};

// Deletes one or more records by id, limited to the current account.
export const remove: Handler = async (request, connection) => {
  const user = viewer(request, connection), kind = kindOf(request);
  if (!user) return fail(401, "Log in first");
  if (!kind) return fail(404, "Unknown list");
  const ids = (Array.isArray(request.body.ids) ? request.body.ids : []).map(Number).filter(Number.isFinite);
  const statement = connection.prepare(`DELETE FROM "${kind.table}" WHERE "id" = ? AND "user_id" = ?`);
  connection.transaction(() => { for (const id of ids) statement.run(id, user.id); })();
  return ok({ deleted: ids.length });
};
