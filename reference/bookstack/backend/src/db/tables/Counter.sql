-- Monotonic sequence for recency ordering; independent of the wall clock.
CREATE TABLE IF NOT EXISTS "Counter" ("name" TEXT PRIMARY KEY, "value" INTEGER NOT NULL);
