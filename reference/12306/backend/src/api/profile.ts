import { hashPassword, verifyPassword } from "./auth.js";
import { EMAIL, fail, MOBILE, ok, raw, text, viewer, type Handler } from "./common.js";

type Row = { id: number; username: string; email: string; mobile: string; password_hash: string; name: string; passport: string; nationality: string; gender: string; passenger_type: string; security_email: string };
const load = (connection: Parameters<Handler>[1], id: number) => connection.prepare('SELECT * FROM "User" WHERE "id" = ?').get(id) as Row;
const shape = (row: Row) => ({ username: row.username, name: row.name, gender: row.gender, nationality: row.nationality, idType: "Foreign passport", passport: row.passport,
  email: row.email, mobile: row.mobile, maskedMobile: `(+86) ${row.mobile.slice(0, 3)}****${row.mobile.slice(-4)}`, passengerType: row.passenger_type, securityEmail: row.security_email });

export const get: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  return user ? ok({ profile: shape(load(connection, user.id)) }) : fail(401, "Please log in.");
};

const strong = (value: string) => value.length >= 8 && /[A-Za-z]/.test(value) && /\d/.test(value);

// Essential (gender + password), contact (email) and additional (passenger type) sections save independently.
export const update: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const section = text(request.body.section);
  if (section === "essential") {
    const password = raw(request.body.password), gender = text(request.body.gender);
    if (!strong(password)) return fail(422, "Please enter a valid password.");
    connection.prepare('UPDATE "User" SET "gender" = ?, "password_hash" = ? WHERE "id" = ?').run(gender === "Female" ? "Female" : "Male", hashPassword(password), user.id);
  } else if (section === "contact") {
    const email = text(request.body.email);
    if (!EMAIL.test(email)) return fail(422, "Invalid email address format.");
    connection.prepare('UPDATE "User" SET "email" = ? WHERE "id" = ?').run(email, user.id);
  } else if (section === "additional") {
    const type = text(request.body.passengerType);
    if (!["Adult", "Child"].includes(type)) return fail(422, "Please choose a passenger type.");
    connection.prepare('UPDATE "User" SET "passenger_type" = ? WHERE "id" = ?').run(type, user.id);
  } else return fail(400, "Unknown section");
  return ok({ profile: shape(load(connection, user.id)) });
};

export const changePassword: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const current = raw(request.body.current), next = raw(request.body.next), confirm = raw(request.body.confirm);
  if (!current || !next || !confirm) return fail(422, "Please fill in all password fields.");
  if (!verifyPassword(current, load(connection, user.id).password_hash)) return fail(403, "Incorrect current password.");
  if (next !== confirm) return fail(422, "New passwords do not match.");
  connection.prepare('UPDATE "User" SET "password_hash" = ? WHERE "id" = ?').run(hashPassword(next), user.id);
  return ok({ changed: true });
};

export const changeMailbox: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const email = text(request.body.email), password = raw(request.body.password);
  if (!email || !password) return fail(422, "Please fill in the new email and password.");
  if (!verifyPassword(password, load(connection, user.id).password_hash)) return fail(403, "Incorrect password.");
  if (!EMAIL.test(email)) return fail(422, "Invalid email address format.");
  connection.prepare('UPDATE "User" SET "security_email" = ? WHERE "id" = ?').run(email, user.id);
  return ok({ profile: shape(load(connection, user.id)) });
};

export const changeMobile: Handler = async (request, connection) => {
  const user = viewer(request, connection);
  if (!user) return fail(401, "Please log in.");
  const mobile = text(request.body.mobile), password = raw(request.body.password);
  if (!mobile || !password) return fail(422, "Please fill in the new mobile number and password.");
  if (!verifyPassword(password, load(connection, user.id).password_hash)) return fail(403, "Incorrect password.");
  if (!MOBILE.test(mobile)) return fail(422, "Invalid mobile number format.");
  if (connection.prepare('SELECT 1 FROM "User" WHERE "mobile" = ? AND "id" != ?').get(mobile, user.id)) return fail(409, "This mobile number is already in use.");
  connection.prepare('UPDATE "User" SET "mobile" = ? WHERE "id" = ?').run(mobile, user.id);
  return ok({ profile: shape(load(connection, user.id)) });
};
