import { COOKIE, hashPassword, sessionToken, verifyPassword } from "./auth.js";
import { EMAIL, fail, ok, raw, startSession, text, viewer, type Handler } from "./common.js";

type UserRow = { id: number; username: string; password_hash: string };

export const current: Handler = async (request, connection) => ok({ user: viewer(request, connection) ?? null });

export const login: Handler = async (request, connection) => {
  const account = text(request.body.account), password = raw(request.body.password);
  if (!account || !password) return fail(422, "Please enter your username/email/phone number and password.");
  const user = connection.prepare('SELECT "id", "username", "password_hash" FROM "User" WHERE "username" = ? OR lower("email") = lower(?) OR "mobile" = ?').get(account, account, account) as UserRow | undefined;
  if (!user) return fail(404, "User not found.");
  if (!verifyPassword(password, user.password_hash)) return fail(401, "Incorrect password.");
  return { status: 200, body: { user: { id: user.id, name: user.username } }, headers: startSession(connection, user.id) };
};

export const logout: Handler = async (request, connection) => {
  const token = sessionToken(request);
  if (token) connection.prepare('DELETE FROM "Session" WHERE "token" = ?').run(token);
  return { status: 200, body: { ok: true }, headers: { "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0` } };
};

const REQUIRED = ["nationality", "name", "passport", "expiration", "birth", "gender", "username", "password", "confirm", "email"];

export const register: Handler = async (request, connection) => {
  const body = Object.fromEntries(REQUIRED.map(key => [key, key === "password" || key === "confirm" ? raw(request.body[key]) : text(request.body[key])]));
  if (REQUIRED.some(key => !body[key] || (key === "nationality" && body[key] === "Please select"))) return fail(422, "Please fill in all required fields.");
  if (connection.prepare('SELECT 1 FROM "User" WHERE "passport" = ?').get(body.passport)) return fail(409, "Passport number already exists.");
  if (connection.prepare('SELECT 1 FROM "User" WHERE "username" = ?').get(body.username)) return fail(409, "Username already exists.");
  if (body.password !== body.confirm) return fail(422, "Passwords do not match.");
  if (!EMAIL.test(body.email)) return fail(422, "Invalid email address format.");
  if (request.body.agree !== true) return fail(422, "Please agree to the Terms of Service and Privacy Policy.");
  connection.prepare('INSERT INTO "User" ("username", "email", "password_hash", "name", "passport", "nationality", "gender", "birth", "expiration", "security_email") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
    .run(body.username, body.email, hashPassword(body.password), body.name, body.passport, body.nationality, body.gender, body.birth, body.expiration, body.email);
  return ok({ registered: true }, 201);
};

// Two-step recovery: verify email + ID number, then set the new password.
export const recover: Handler = async (request, connection) => {
  const email = text(request.body.email), passport = text(request.body.passport);
  if (!email || !passport) return fail(422, "Please enter your email and ID number.");
  const user = connection.prepare('SELECT "id" FROM "User" WHERE lower("email") = lower(?) AND "passport" = ?').get(email, passport) as { id: number } | undefined;
  if (!user) return fail(404, "Email address and ID number do not match.");
  if (request.body.password === undefined) return ok({ verified: true });
  const password = raw(request.body.password);
  if (!password || !raw(request.body.confirm)) return fail(422, "Please fill in all password fields.");
  if (password !== raw(request.body.confirm)) return fail(422, "Passwords do not match.");
  connection.prepare('UPDATE "User" SET "password_hash" = ? WHERE "id" = ?').run(hashPassword(password), user.id);
  return ok({ reset: true });
};
