CREATE TABLE IF NOT EXISTS "Favorite" (
    "user_id" INTEGER NOT NULL REFERENCES "User" ("id") ON DELETE CASCADE,
    "item_type" TEXT NOT NULL CHECK ("item_type" IN ('shelf', 'book', 'chapter', 'page')),
    "item_id" INTEGER NOT NULL,
    "seq" INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY ("user_id", "item_type", "item_id")
);
