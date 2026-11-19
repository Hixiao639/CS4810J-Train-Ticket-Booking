import { COOKIE, hashPassword, sessionToken, verifyPassword } from "./auth.js";
import { fail, ok, startSession, strongPassword, text, viewer, type Handler } from "./common.js";

const CODE = "123456";

export const current: Handler = async (request, connection) => ok({ user: viewer(request, connection) ?? null });

// Password login accepts email, username or mobile as the account identifier.
export const login: Handler = async (request, connection) => {
  const account = text(request.body.account), password = typeof request.body.password === "string" ? request.body.password : "";
  if (!account) return fail(422, "Enter your account");
  if (!password) return fail(422, "Enter your password");
  if (request.body.agree !== true) return fail(422, "Agree to terms first");
  const user = connection.prepare('SELECT "id", "password_hash" FROM "User" WHERE lower("email") = lower(?) OR "username" = ? OR "mobile" = ?').get(account, account, account) as { id: number; password_hash: string | null } | undefined;
  if (!user || !user.password_hash || !verifyPassword(password, user.password_hash)) return fail(401, "Incorrect account or password");
  return { status: 200, body: { ok: true }, headers: startSession(connection, user.id) };
};

export const sendCode: Handler = async (request, connection) => {
  const target = text(request.body.target), purpose = text(request.body.purpose) || "login";
  if (!target) return fail(422, purpose === "email" ? "Email unavailable" : "Enter your mobile number");
  connection.prepare('INSERT INTO "SmsCode" ("target", "purpose", "code") VALUES (?, ?, ?) ON CONFLICT ("target", "purpose") DO UPDATE SET "code" = excluded."code"').run(target, purpose, CODE);
  return ok({ sent: true });
};

function checkCode(connection: Parameters<Handler>[1], target: string, purpose: string, code: string) {
  if (!code) return "Enter your verification code";
  const row = connection.prepare('SELECT "code" FROM "SmsCode" WHERE "target" = ? AND "purpose" = ?').get(target, purpose) as { code: string } | undefined;
  if (!row) return "Send a verification code first";
  if (row.code !== code) return "Incorrect verification code";
  return "";
}

export const smsLogin: Handler = async (request, connection) => {
  const mobile = text(request.body.mobile), code = text(request.body.code);
  if (!mobile) return fail(422, "Enter your mobile number");
  const problem = checkCode(connection, mobile, "login", code);
  if (problem) return fail(422, problem);
  if (request.body.agree !== true) return fail(422, "Agree to terms first");
  connection.prepare('DELETE FROM "SmsCode" WHERE "target" = ? AND "purpose" = \'login\'').run(mobile);
  let user = connection.prepare('SELECT "id" FROM "User" WHERE "mobile" = ?').get(mobile) as { id: number } | undefined;
  if (!user) user = { id: Number(connection.prepare('INSERT INTO "User" ("mobile", "name") VALUES (?, ?)').run(mobile, mobile).lastInsertRowid) };
  return { status: 200, body: { ok: true }, headers: startSession(connection, user.id) };
};

export const verifyRegistration: Handler = async (request, connection) => {
  const mobile = text(request.body.mobile), code = text(request.body.code);
  if (!mobile) return fail(422, "Enter your mobile number");
  const problem = checkCode(connection, mobile, "register", code);
  if (problem) return fail(422, problem);
  if (connection.prepare('SELECT 1 FROM "User" WHERE "mobile" = ?').get(mobile)) return fail(409, "This mobile number is already registered");
  return ok({ verified: true });
};

export const register: Handler = async (request, connection) => {
  const mobile = text(request.body.mobile), code = text(request.body.code);
  const password = typeof request.body.password === "string" ? request.body.password : "", confirm = typeof request.body.confirm === "string" ? request.body.confirm : "";
  const problem = checkCode(connection, mobile, "register", code);
  if (problem) return fail(422, problem);
  if (!strongPassword(password)) return fail(422, "Password must contain letters and numbers and be at least 8 characters");
  if (password !== confirm) return fail(422, "Passwords do not match");
  if (connection.prepare('SELECT 1 FROM "User" WHERE "mobile" = ?').get(mobile)) return fail(409, "This mobile number is already registered");
  connection.prepare('INSERT INTO "User" ("mobile", "password_hash", "name") VALUES (?, ?, ?)').run(mobile, hashPassword(password), mobile);
  connection.prepare('DELETE FROM "SmsCode" WHERE "target" = ? AND "purpose" = \'register\'').run(mobile);
  return ok({ registered: true }, 201);
};

export const logout: Handler = async (request, connection) => {
  const token = sessionToken(request);
  if (token) connection.prepare('DELETE FROM "Session" WHERE "token" = ?').run(token);
  return { status: 200, body: { ok: true }, headers: { "Set-Cookie": `${COOKIE}=; Path=/; Max-Age=0` } };
};

export { verifyPassword };
