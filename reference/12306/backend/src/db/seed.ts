import type Database from "better-sqlite3";
import { hashPassword } from "../api/auth.js";

// Verified accounts named across the requirement; all use Password123!. Given identities keep their published passport and mobile.
const ACCOUNTS: [string, string?, string?][] = [
  ["registered_user", "P20260010", "13800000010"], ["reset_user", "P20260011"], ["reset_mismatch_user", "P20260012"], ["personal_center_user", undefined, "13800000020"],
  ["orders_empty_user"], ["orders_unpaid_user"], ["orders_upcoming_user"], ["orders_refund_user"], ["orders_history_user"], ["orders_cancelled_user"],
  ["orders_cancel_center_user"], ["orders_unpaid_dismiss_user"], ["profile_user", undefined, "13800000030"], ["profile_essential_user"], ["profile_invalid_password_user"],
  ["profile_contact_user"], ["profile_additional_user"], ["profile_mailbox_update_user"], ["profile_mobile_update_user", undefined, "13800000032"],
  ["security_password_change_user"], ["security_password_user"], ["passenger_manager_user"], ["bookable_user"], ["booking_submit_user"], ["booking_confirm_user"],
  ["booking_edit_user"], ["booking_payment_user"], ["booking_cancel_user"], ["booking_paid_user"], ["booking_unpaid_user"], ["booking_upcoming_user"], ["booking_cancelled_user"],
];
const seats = (business: [number, number | "Enough"], first: [number, number | "Enough"], second: [number, number | "Enough"], standing: [number, number | "Enough"]) =>
  JSON.stringify({ "Business-class seat": business, "First-class seat": first, "Second-class seat": second, "Standing ticket": standing });
// [number, from city, to city, from station, to station, departure, arrival, duration, seats]
const SHANGHAI_BEIJING: [string, string, string, string, string, string, string, number, string][] = [
  ["G1001", "Shanghai", "Beijing", "Shanghai Hongqiao", "Beijing South", "08:00", "13:00", 300, seats([1870, 1], [967, 0], [576, 0], [576, "Enough"])],
  ["G1002", "Shanghai", "Beijing", "Shanghai", "Beijing", "13:00", "19:00", 360, seats([1950, 5], [1010, 12], [600, 40], [600, "Enough"])],
  ["K1003", "Shanghai", "Beijing", "Shanghai", "Beijing South", "00:30", "15:30", 900, seats([620, 0], [420, 6], [200, "Enough"], [200, "Enough"])],
];

export function seedDatabase(connection: Database.Database): void {
  if (connection.prepare('SELECT 1 FROM "User" LIMIT 1').get()) return;
  connection.transaction(() => {
    const password = hashPassword("Password123!");
    const users: Record<string, number> = {};
    ACCOUNTS.forEach(([username, passport, mobile], index) => {
      users[username] = Number(connection.prepare('INSERT INTO "User" ("username", "email", "mobile", "password_hash", "name", "passport", "nationality", "gender", "birth", "expiration", "security_email") VALUES (?, ?, ?, ?, ?, ?, \'China\', \'Male\', \'1990-01-01\', \'2030-12-31\', ?)')
        .run(username, `${username}@example.com`, mobile ?? `1390000${String(100 + index).padStart(4, "0")}`, password, username, passport ?? `H2026${String(100 + index).padStart(4, "0")}`, `${username}@example.com`).lastInsertRowid);
    });
    const train = connection.prepare('INSERT INTO "Train" ("number", "date", "from_city", "to_city", "from_station", "to_station", "departure", "arrival", "duration", "seats", "refund_deadline") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)');
    for (const date of ["2026-07-21", "2026-07-22"]) for (const row of SHANGHAI_BEIJING) train.run(...row.slice(0, 1), date, ...row.slice(1), null);
    train.run("G2002", "2026-07-22", "Shanghai", "Beijing", "Shanghai Hongqiao", "Beijing", "18:00", "23:30", 330, seats([1800, 3], [930, 8], [553, 20], [553, "Enough"]), "2026-07-22T00:00:00+08:00");
    train.run("G3001", "2026-07-21", "Beijing", "Shanghai", "Beijing South", "Shanghai Hongqiao", "09:00", "13:30", 270, seats([1748, 4], [933, 10], [553, 30], [553, "Enough"]), null);
    train.run("G3002", "2026-07-21", "Beijing", "Shanghai", "Beijing South", "Shanghai", "15:00", "20:00", 300, seats([1748, 2], [933, 6], [553, 18], [553, "Enough"]), null);
    const plan = connection.prepare('INSERT INTO "Plan" ("date", "from_city", "to_city", "data") VALUES (\'2026-07-21\', \'Yancheng\', \'Lhasa\', ?)');
    plan.run(JSON.stringify({ first: { number: "D2001", from: "Yancheng", to: "Beijing", departure: "08:00", arrival: "12:00", duration: 240, price: 200 },
      second: { number: "Z21", from: "Beijing", to: "Lhasa", departure: "13:00", arrival: "19:00", duration: 1800, price: 400 }, wait: 60, total: 2100, via: "Beijing" }));
    plan.run(JSON.stringify({ first: { number: "D2002", from: "Yancheng", to: "Xian", departure: "06:00", arrival: "11:00", duration: 300, price: 180 },
      second: { number: "Z22", from: "Xian", to: "Lhasa", departure: "13:00", arrival: "16:00", duration: 1620, price: 420 }, wait: 120, total: 2040, via: "Xian" }));
    // A 20-minute connection does not qualify (minimum wait 30 minutes); it is published but never offered.
    plan.run(JSON.stringify({ first: { number: "D2003", from: "Yancheng", to: "Chengdu", departure: "07:00", arrival: "12:00", duration: 300, price: 260 },
      second: { number: "Z23", from: "Chengdu", to: "Lhasa", departure: "12:20", arrival: "22:00", duration: 2020, price: 380 }, wait: 20, total: 2340, via: "Chengdu" }));
    const g1001 = (connection.prepare('SELECT "id" FROM "Train" WHERE "number" = \'G1001\' AND "date" = \'2026-07-21\'').get() as { id: number }).id;
    const historyTrain = Number(train.run("G1001", "2026-07-19", "Shanghai", "Beijing", "Shanghai Hongqiao", "Beijing South", "08:00", "13:00", 300, seats([1870, 0], [967, 0], [576, 0], [576, 0]), null).lastInsertRowid);
    void g1001;
    connection.prepare('INSERT INTO "Orders" ("user_id", "train_id", "passengers", "total", "status", "booked_on") VALUES (?, ?, ?, 1870, \'completed\', \'2026-07-18\')')
      .run(users.orders_history_user, historyTrain, JSON.stringify([{ name: "Historical Passenger", passport: "P20260099", seat: "Business-class seat", type: "Adult", price: 1870 }]));
  })();
}
