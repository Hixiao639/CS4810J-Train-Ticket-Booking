import { randomBytes } from "node:crypto";
import { COOKIE, hashPassword, sessionToken, verifyPassword } from "./auth.js";
import { customer, fail, ok, text, type Handler } from "./common.js";

const profile = (row: { id: number; email: string; first_name: string; last_name: string }) => ({ id: row.id, email: row.email, firstName: row.first_name, lastName: row.last_name, name: `${row.first_name} ${row.last_name}` });
const cookie = (token: string, remember: boolean) => `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax${remember ? "; Max-Age=2592000" : ""}`;

export const current: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return ok({ user: null });
  return ok({ user: profile(connection.prepare('SELECT * FROM "Customer" WHERE "id" = ?').get(user.id) as never) });
};

export const login: Handler = async (request, connection) => {
  const email = text(request.body.email).trim().toLowerCase();
  const row = connection.prepare('SELECT * FROM "Customer" WHERE lower("email") = ?').get(email) as { id: number; email: string; first_name: string; last_name: string; password_hash: string } | undefined;
  if (!row || !verifyPassword(text(request.body.password), row.password_hash)) return fail(401, "Authentication failed.");
  const token = randomBytes(24).toString("hex");
  connection.prepare('INSERT INTO "Session" ("token", "user_id", "remember") VALUES (?, ?, ?)').run(token, row.id, request.body.remember === true ? 1 : 0);
  return { status: 200, body: { user: profile(row) }, headers: { "Set-Cookie": cookie(token, request.body.remember === true) } };
};

export const logout: Handler = async (request, connection) => {
  const token = sessionToken(request);
  if (token) connection.prepare('DELETE FROM "Session" WHERE "token" = ?').run(token);
  return { status: 200, body: { user: null }, headers: { "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0` } };
};

export const register: Handler = async (request, connection) => {
  const email = text(request.body.email).trim().toLowerCase(), password = text(request.body.password);
  const firstName = text(request.body.firstName).trim(), lastName = text(request.body.lastName).trim();
  if (!firstName || !lastName || !email || password.length < 5) return fail(422, "Please fill in all required fields.");
  if (request.body.terms !== true) return fail(422, "Please accept the terms and conditions.");
  if (connection.prepare('SELECT 1 FROM "Customer" WHERE lower("email") = ?').get(email)) return fail(409, "The email is already used, please choose another one or sign in.");
  const id = Number(connection.prepare('INSERT INTO "Customer" ("email", "password_hash", "first_name", "last_name", "title", "birthdate", "newsletter", "offers") VALUES (?, ?, ?, ?, ?, ?, ?, ?)')
    .run(email, hashPassword(password), firstName, lastName, text(request.body.title), text(request.body.birthdate), request.body.newsletter === true ? 1 : 0, request.body.offers === true ? 1 : 0).lastInsertRowid);
  const token = randomBytes(24).toString("hex");
  connection.prepare('INSERT INTO "Session" ("token", "user_id") VALUES (?, ?)').run(token, id);
  return { status: 201, body: { user: profile(connection.prepare('SELECT * FROM "Customer" WHERE "id" = ?').get(id) as never) }, headers: { "Set-Cookie": cookie(token, false) } };
};

// Email and password changes both require the current password (REQ-7.2).
export const update: Handler = async (request, connection) => {
  const user = customer(request, connection);
  if (!user) return fail(401, "Please sign in.");
  const row = connection.prepare('SELECT * FROM "Customer" WHERE "id" = ?').get(user.id) as { password_hash: string };
  if (!verifyPassword(text(request.body.currentPassword), row.password_hash)) return fail(403, "Invalid current password.");
  const email = text(request.body.email).trim().toLowerCase();
  if (email && email !== user.email.toLowerCase()) {
    if (connection.prepare('SELECT 1 FROM "Customer" WHERE lower("email") = ? AND "id" != ?').get(email, user.id)) return fail(409, "The email is already used.");
    connection.prepare('UPDATE "Customer" SET "email" = ? WHERE "id" = ?').run(email, user.id);
  }
  const next = text(request.body.newPassword);
  if (next) connection.prepare('UPDATE "Customer" SET "password_hash" = ? WHERE "id" = ?').run(hashPassword(next), user.id);
  return ok({ user: profile(connection.prepare('SELECT * FROM "Customer" WHERE "id" = ?').get(user.id) as never) });
};

export const resetPassword: Handler = async (request) => {
  const email = text(request.body.email).trim();
  if (!email) return fail(422, "Please enter your email address.");
  return ok({ message: `If this email address has been registered in our shop, a password reset link has been sent by email to ${email}.` });
};
