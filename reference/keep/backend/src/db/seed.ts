import type Database from "better-sqlite3";

// Reminders is the always-present default label (REQ-1.1, REQ-3.2). Settings start unchecked.
export function seedDatabase(connection: Database.Database): void {
  connection.transaction(() => {
    connection.prepare('INSERT OR IGNORE INTO "Label" ("name", "is_default") VALUES (?, 1)').run("Reminders");
    const setting = connection.prepare('INSERT OR IGNORE INTO "Setting" ("key", "value") VALUES (?, 0)');
    setting.run("addNewItemsToBottom");
    setting.run("moveCheckedItemsToBottom");
  })();
}
