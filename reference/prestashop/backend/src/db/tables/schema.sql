CREATE TABLE IF NOT EXISTS "Customer" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "email" TEXT NOT NULL UNIQUE, "password_hash" TEXT NOT NULL,
  "first_name" TEXT NOT NULL, "last_name" TEXT NOT NULL, "title" TEXT NOT NULL DEFAULT '', "birthdate" TEXT NOT NULL DEFAULT '', "newsletter" INTEGER NOT NULL DEFAULT 0, "offers" INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS "Session" ("token" TEXT PRIMARY KEY, "user_id" INTEGER NOT NULL REFERENCES "Customer" ("id") ON DELETE CASCADE, "remember" INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS "Product" ("id" INTEGER PRIMARY KEY, "name" TEXT NOT NULL UNIQUE, "category" TEXT NOT NULL, "brand" TEXT NOT NULL, "composition" TEXT NOT NULL,
  "reference" TEXT NOT NULL, "description" TEXT NOT NULL, "features" TEXT NOT NULL, "position" INTEGER NOT NULL, "popular" INTEGER NOT NULL DEFAULT 0);
-- One row per size/color combination; the first row (lowest id) is the product's default combination.
CREATE TABLE IF NOT EXISTS "Combination" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "product_id" INTEGER NOT NULL REFERENCES "Product" ("id"), "size" TEXT NOT NULL,
  "color" TEXT NOT NULL, "price" REAL NOT NULL, "regular_price" REAL NOT NULL, "stock" INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS "Review" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "product_id" INTEGER NOT NULL REFERENCES "Product" ("id"), "author" TEXT NOT NULL, "title" TEXT NOT NULL, "body" TEXT NOT NULL, "rating" INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS "Cart" ("token" TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS "CartItem" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "cart" TEXT NOT NULL REFERENCES "Cart" ("token") ON DELETE CASCADE, "combination_id" INTEGER NOT NULL REFERENCES "Combination" ("id"), "quantity" INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS "Address" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "customer_id" INTEGER NOT NULL REFERENCES "Customer" ("id") ON DELETE CASCADE, "alias" TEXT NOT NULL,
  "first_name" TEXT NOT NULL, "last_name" TEXT NOT NULL, "address" TEXT NOT NULL, "postal_code" TEXT NOT NULL, "city" TEXT NOT NULL, "country" TEXT NOT NULL, "phone" TEXT NOT NULL, UNIQUE ("customer_id", "alias"));
CREATE TABLE IF NOT EXISTS "Orders" ("reference" TEXT PRIMARY KEY, "customer_id" INTEGER REFERENCES "Customer" ("id"), "placed_at" TEXT NOT NULL, "status" TEXT NOT NULL,
  "carrier" TEXT NOT NULL, "payment" TEXT NOT NULL, "shipping" REAL NOT NULL, "total" REAL NOT NULL, "address" TEXT NOT NULL, "invoice_address" TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS "OrderItem" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "reference" TEXT NOT NULL REFERENCES "Orders" ("reference") ON DELETE CASCADE, "combination_id" INTEGER NOT NULL,
  "name" TEXT NOT NULL, "size" TEXT NOT NULL, "color" TEXT NOT NULL, "price" REAL NOT NULL, "quantity" INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS "Wishlist" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "customer_id" INTEGER NOT NULL REFERENCES "Customer" ("id") ON DELETE CASCADE, "name" TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS "WishlistItem" ("wishlist_id" INTEGER NOT NULL REFERENCES "Wishlist" ("id") ON DELETE CASCADE, "product_id" INTEGER NOT NULL REFERENCES "Product" ("id"), PRIMARY KEY ("wishlist_id", "product_id"));
