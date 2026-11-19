import type Database from "better-sqlite3";
import { hashPassword } from "../api/auth.js";
import { SEED_ACCOUNTS } from "./accounts.js";

// The deterministic business world published with the acceptance suite (fixtures/data.ts SEED_WORLD).
export function seedDatabase(connection: Database.Database): void {
  if (connection.prepare('SELECT 1 FROM "User" LIMIT 1').get()) return;
  connection.transaction(() => {
    const password = hashPassword("Travel1234");
    const users: Record<string, number> = {};
    for (const [key, account] of Object.entries(SEED_ACCOUNTS)) {
      users[key] = Number(connection.prepare('INSERT INTO "User" ("key", "email", "username", "mobile", "password_hash", "name", "nickname", "real_name", "gender", "birth_date") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)')
        .run(key, account.email ?? null, account.username ?? null, account.mobile ?? null, account.email ? password : null, account.nickname ?? "Ctrip traveler",
          account.nickname ?? "", account.real_name ?? "", account.gender ?? "", account.birth_date ?? "").lastInsertRowid);
    }
    const flight = connection.prepare('INSERT INTO "Flight" ("number", "origin", "destination", "date", "airline", "stops", "fare", "taxes", "departure", "arrival", "on_time") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)');
    flight.run("CZ3401", "Chengdu", "Guangzhou", "2026-07-21", "China Southern", "nonstop", 320, 70, "11:00", "13:25", 95);
    flight.run("JD5162", "Chengdu", "Guangzhou", "2026-07-21", "Other airline", "stopover", 460, 70, "09:00", "13:40", 88);
    flight.run("MU5234", "Chengdu", "Guangzhou", "2026-07-21", "Other airline", "nonstop", 580, 70, "07:30", "09:55", 91);
    flight.run("CZ3401", "Chengdu", "Guangzhou", "2026-07-22", "China Southern", "nonstop", 320, 70, "11:00", "13:25", 95);

    const order = connection.prepare('INSERT INTO "Orders" ("number", "user_id", "flight", "origin", "destination", "date", "total", "status", "deadline", "passengers") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)');
    const deadline = "2026-07-19T01:00:00.000Z"; // one hour after the benchmark clock (2026-07-19T08:00+08:00)
    order.run("CTRIP20260721001", users.order_read, "JD5162", "Chengdu", "Guangzhou", "2026-07-21", 530, "Pending payment", deadline, '["Zhang San"]');
    order.run("CTRIP20260722002", users.order_read, "CZ3401", "Chengdu", "Guangzhou", "2026-07-22", 390, "Not traveled", null, '["Zhang San"]');
    order.run("CTRIP20260718003", users.order_read, "MU5234", "Chengdu", "Guangzhou", "2026-07-18", 650, "Pending review", null, '["Zhang San"]');
    order.run("CTRIP20260721004", users.order_cancel, "JD5162", "Chengdu", "Guangzhou", "2026-07-21", 530, "Pending payment", deadline, '["Zhang San"]');

    const traveler = connection.prepare('INSERT INTO "Traveler" ("user_id", "name", "id_number") VALUES (?, ?, ?)');
    traveler.run(users.personal_read, "Li Si", "110101199001021232");
    traveler.run(users.user, "Zhang San", "110101199001011237");
    traveler.run(users.user, "Li Si", "110101199001021232");
    connection.prepare('INSERT INTO "Address" ("user_id", "recipient", "city", "district", "street", "mobile") VALUES (?, ?, ?, ?, ?, ?)')
      .run(users.personal_read, "Zhang San", "Shanghai", "Pudong New Area", "No. 100 Century Avenue", "13800000027");
    connection.prepare('INSERT INTO "Contact" ("user_id", "name", "mobile", "email", "is_default") VALUES (?, ?, ?, ?, 1)').run(users.contact_search, "Zhang San", "13800000017", "zhang.san@example.com");
    connection.prepare('INSERT INTO "InvoiceTitle" ("user_id", "type", "name", "taxpayer_id") VALUES (?, ?, ?, ?)').run(users.invoice_search, "Company", "Shanghai Example Technology Co., Ltd.", "91310000123456789A");

    const status = connection.prepare('INSERT INTO "StatusRecord" ("number", "date", "origin", "destination", "airline", "departure", "arrival", "status", "check_in", "gate", "carousel") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)');
    status.run("JD5162", "2026-07-21", "Chengdu", "Guangzhou", "Other airline", "09:00", "13:40", "Scheduled", "H14-H25", "B12", "6");
    status.run("MU5234", "2026-07-21", "Shanghai", "Beijing", "China Eastern", "09:00", "11:30", "Scheduled", "", "", "");

    const voucher = connection.prepare('INSERT INTO "Voucher" ("user_id", "order_number", "date", "status") VALUES (?, ?, ?, ?)');
    voucher.run(users.voucher_read, "CTRIP20260718004", "2026-07-18", "Completed");
    voucher.run(users.voucher_pending, "CTRIP20260721005", "2026-07-19", "Pending");
    voucher.run(users.voucher_history, "CTRIP20260514001", "2026-05-14", "Pending");
  })();
}
