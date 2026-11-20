import type Database from "better-sqlite3";
import { randomBytes } from "node:crypto";
import type { ApiRequest, ApiResponse } from "./types.js";
import { COOKIE, currentUser } from "./auth.js";

export type Handler = (request: ApiRequest, connection: Database.Database) => Promise<ApiResponse>;
export const ok = (body: unknown, status = 200): ApiResponse => ({ status, body });
export const fail = (status: number, error: string): ApiResponse => ({ status, body: { error } });
export const text = (value: unknown) => (typeof value === "string" ? value.trim() : "");
export const viewer = (request: ApiRequest, connection: Database.Database) => currentUser(request, connection);

export function startSession(connection: Database.Database, userId: number) {
  const token = randomBytes(24).toString("hex");
  connection.prepare('INSERT INTO "Session" ("token", "user_id") VALUES (?, ?)').run(token, userId);
  return { "Set-Cookie": `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Lax` };
}

export const maskMobile = (mobile: string | null) => (mobile ? `${mobile.slice(0, 3)}****${mobile.slice(-4)}` : "");
export const maskEmail = (email: string | null) => {
  if (!email) return "";
  const [local, domain] = email.split("@");
  return `${local.slice(0, 1)}***@${domain}`;
};
export const maskId = (id: string) => (id.length > 10 ? `${id.slice(0, 6)}${"*".repeat(id.length - 10)}${id.slice(-4)}` : id);

// Mainland resident ID (GB 11643): 17 digits plus a weighted mod-11 check character.
export function validResidentId(value: string): boolean {
  if (!/^\d{17}[\dXx]$/.test(value)) return false;
  const weights = [7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2];
  const sum = weights.reduce((total, weight, index) => total + weight * Number(value[index]), 0);
  return "10X98765432"[sum % 11] === value[17].toUpperCase();
}

export const strongPassword = (password: string) => password.length >= 8 && /[A-Za-z]/.test(password) && /\d/.test(password);
