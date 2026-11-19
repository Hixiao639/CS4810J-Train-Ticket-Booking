CREATE TABLE IF NOT EXISTS "Book" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT,
    "name" TEXT NOT NULL,
    "description" TEXT NOT NULL DEFAULT '',
    "tags" TEXT NOT NULL DEFAULT '',
    "cover" TEXT,
    "default_template" TEXT,
    "updated_seq" INTEGER NOT NULL DEFAULT 0
);
