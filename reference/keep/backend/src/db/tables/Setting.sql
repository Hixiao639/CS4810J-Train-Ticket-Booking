CREATE TABLE IF NOT EXISTS "Setting" (
    "key" TEXT NOT NULL PRIMARY KEY,
    "value" INTEGER NOT NULL CHECK ("value" IN (0, 1))
);
