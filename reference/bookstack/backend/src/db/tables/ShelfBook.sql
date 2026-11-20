CREATE TABLE IF NOT EXISTS "ShelfBook" (
    "shelf_id" INTEGER NOT NULL REFERENCES "Shelf" ("id") ON DELETE CASCADE,
    "book_id" INTEGER NOT NULL REFERENCES "Book" ("id") ON DELETE CASCADE,
    PRIMARY KEY ("shelf_id", "book_id")
);
