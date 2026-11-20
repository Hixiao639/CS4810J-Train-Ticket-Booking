import { hashPassword, verifyPassword } from "./auth.js";
import { fail, maskEmail, maskMobile, ok, text, viewer, type Handler } from "./common.js";

type Row = { id: number; email: string | null; mobile: string | null; password_hash: string | null; nickname: string; real_name: string; gender: string; birth_date: string };
const load = (connection: Parameters<Handler>[1], id: number) => connection.prepare('SELECT * FROM "User" WHERE "id" = ?').get(id) as Row;

export const get: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const row = load(connection, user.id);
  return ok({ profile: { mobile: maskMobile(row.mobile), email: maskEmail(row.email), nickname: row.nickname, realName: row.real_name, gender: row.gender, birthDate: row.birth_date } });
};

export const update: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const birthDate = text(request.body.birthDate);
  if (birthDate && !/^\d{4}-\d{2}-\d{2}$/.test(birthDate)) return fail(422, "Enter the date as YYYY-MM-DD");
  connection.prepare('UPDATE "User" SET "nickname" = ?, "real_name" = ?, "gender" = ?, "birth_date" = ? WHERE "id" = ?')
    .run(text(request.body.nickname), text(request.body.realName), text(request.body.gender), birthDate, user.id);
  return ok({ updated: true });
};

// A successful password change ends every session of the account (sign in again).
export const changePassword: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const row = load(connection, user.id);
  const current = typeof request.body.current === "string" ? request.body.current : "", next = typeof request.body.next === "string" ? request.body.next : "";
  if (!row.password_hash || !verifyPassword(current, row.password_hash)) return fail(403, "Current password is incorrect");
  if (next.length < 8 || !/[A-Za-z]/.test(next) || !/\d/.test(next)) return fail(422, "Password must contain letters and numbers and be at least 8 characters");
  if (next !== request.body.confirm) return fail(422, "Passwords do not match");
  connection.prepare('UPDATE "User" SET "password_hash" = ? WHERE "id" = ?').run(hashPassword(next), user.id);
  connection.prepare('DELETE FROM "Session" WHERE "user_id" = ?').run(user.id);
  return { status: 200, body: { changed: true }, headers: { "Set-Cookie": "ctrip_session=; Path=/; Max-Age=0" } };
};

export const verifyPhoneChange: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const row = load(connection, user.id), phone = text(request.body.phone);
  if (!row.password_hash || !verifyPassword(typeof request.body.password === "string" ? request.body.password : "", row.password_hash)) return fail(403, "Login password is incorrect");
  if (!/^1\d{10}$/.test(phone)) return fail(422, "Enter a valid mobile number");
  connection.prepare('INSERT INTO "SmsCode" ("target", "purpose", "code") VALUES (?, \'phone\', \'123456\') ON CONFLICT ("target", "purpose") DO UPDATE SET "code" = excluded."code"').run(phone);
  return ok({ sentTo: phone });
};

export const verifyEmailChange: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const row = load(connection, user.id), code = text(request.body.code);
  const sent = connection.prepare('SELECT "code" FROM "SmsCode" WHERE "target" = ? AND "purpose" = \'email\'').get(row.email ?? "") as { code: string } | undefined;
  if (!code) return fail(422, "Enter your verification code");
  if (!sent) return fail(422, "Send a verification code first");
  if (sent.code !== code) return fail(422, "Incorrect verification code");
  return ok({ verified: true });
};

export const sendEmailCode: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Log in first");
  const row = load(connection, user.id);
  connection.prepare('INSERT INTO "SmsCode" ("target", "purpose", "code") VALUES (?, \'email\', \'123456\') ON CONFLICT ("target", "purpose") DO UPDATE SET "code" = excluded."code"').run(row.email ?? "");
  return ok({ sent: true });
};
