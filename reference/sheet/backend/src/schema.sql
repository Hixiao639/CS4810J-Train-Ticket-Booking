CREATE TABLE IF NOT EXISTS "Workbook" (
  "id" TEXT PRIMARY KEY,
  "name" TEXT NOT NULL,
  "updated_at" TEXT NOT NULL,
  "updated_ms" INTEGER NOT NULL,
  "rev" INTEGER NOT NULL DEFAULT 0,
  "doc" TEXT NOT NULL
);
