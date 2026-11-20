import { randomBytes } from "node:crypto";
import { COOKIE, hashPassword, sessionToken, verifyPassword } from "./auth.js";
import { fail, ok, reputation, text, viewer, type Handler } from "./common.js";
import { now } from "../db/clock.js";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const sessionCookie = (token: string) => `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000`;

export const current: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  return ok({ user: user ? { ...user, reputation: reputation(connection, user.id) } : null });
};

export const login: Handler = async (request, connection) => {
  const email = text(request.body.email).trim().toLowerCase(), password = text(request.body.password);
  const errors: Record<string, string> = {};
  if (!email) errors.email = "Email cannot be empty";
  else if (!EMAIL.test(email)) errors.email = "The email is not a valid email address";
  if (!password) errors.password = "Password cannot be empty";
  if (Object.keys(errors).length) return { status: 422, body: { errors } };
  const user = connection.prepare('SELECT "id", "name", "email", "password_hash" FROM "User" WHERE lower("email") = ?').get(email) as { id: number; name: string; email: string; password_hash: string } | undefined;
  if (!user) return { status: 401, body: { errors: { email: "No account found with this email" } } };
  if (!verifyPassword(password, user.password_hash)) return { status: 401, body: { errors: { form: "The email or password does not match any account" } } };
  const token = randomBytes(24).toString("hex");
  connection.prepare('INSERT INTO "Session" ("token", "user_id") VALUES (?, ?)').run(token, user.id);
  return { status: 200, body: { user: { id: user.id, name: user.name, email: user.email } }, headers: { "Set-Cookie": sessionCookie(token) } };
};

export const logout: Handler = async (request, connection) => {
  const token = sessionToken(request);
  if (token) connection.prepare('DELETE FROM "Session" WHERE "token" = ?').run(token);
  return { status: 200, body: { user: null }, headers: { "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0` } };
};

// Registration signs the new account in; without a display name the email is shown (REQ-2.2).
export const signup: Handler = async (request, connection) => {
  const email = text(request.body.email).trim().toLowerCase(), password = text(request.body.password), name = text(request.body.name).trim();
  const errors: Record<string, string> = {};
  if (!email) errors.email = "Email cannot be empty";
  else if (!EMAIL.test(email)) errors.email = "The email is not a valid email address";
  else if (connection.prepare('SELECT 1 FROM "User" WHERE lower("email") = ?').get(email)) errors.email = "Email is already in use";
  if (password.length < 8) errors.password = "Passwords must contain at least 8 characters, including at least 1 letter and 1 number.";
  if (Object.keys(errors).length) return { status: 422, body: { errors } };
  const id = Number(connection.prepare('INSERT INTO "User" ("email", "name", "password_hash", "created_at") VALUES (?, ?, ?, ?)').run(email, name || email, hashPassword(password), now()).lastInsertRowid);
  const token = randomBytes(24).toString("hex");
  connection.prepare('INSERT INTO "Session" ("token", "user_id") VALUES (?, ?)').run(token, id);
  return { status: 201, body: { user: { id, name: name || email, email } }, headers: { "Set-Cookie": sessionCookie(token) } };
};

export { fail };
