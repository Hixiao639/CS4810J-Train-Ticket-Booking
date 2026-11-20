import type Database from "better-sqlite3";
import { hashPassword } from "../api/auth.js";

// The preverified account (REQ-2) and the immutable bootstrap shelf that exposes New Shelf (REQ-4.3).
export function seedDatabase(connection: Database.Database): void {
  connection.transaction(() => {
    if (!connection.prepare('SELECT 1 FROM "User" WHERE "email" = ?').get("bookstack_user@example.com")) {
      connection.prepare('INSERT INTO "User" ("name", "email", "password_hash") VALUES (?, ?, ?)')
        .run("BookStack User", "bookstack_user@example.com", hashPassword("Password123!"));
    }
    if (!connection.prepare('SELECT 1 FROM "Shelf" WHERE "bootstrap" = 1').get()) {
      connection.prepare('INSERT INTO "Shelf" ("name", "description", "tags", "bootstrap") VALUES (?, ?, \'\', 1)')
        .run("Benchmark Bootstrap Shelf", "Entry shelf for the New Shelf creation action.");
    }
  })();
}
