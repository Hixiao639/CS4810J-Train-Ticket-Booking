CREATE TABLE IF NOT EXISTS "User" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "username" TEXT NOT NULL UNIQUE, "email" TEXT NOT NULL, "mobile" TEXT UNIQUE, "password_hash" TEXT NOT NULL,
  "name" TEXT NOT NULL, "passport" TEXT NOT NULL UNIQUE, "nationality" TEXT NOT NULL DEFAULT 'China', "gender" TEXT NOT NULL DEFAULT 'Male', "birth" TEXT NOT NULL DEFAULT '',
  "expiration" TEXT NOT NULL DEFAULT '', "passenger_type" TEXT NOT NULL DEFAULT 'Adult', "security_email" TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS "Session" ("token" TEXT PRIMARY KEY, "user_id" INTEGER NOT NULL REFERENCES "User" ("id") ON DELETE CASCADE);
-- Frequent passengers of an account; the account holder is shown separately and cannot be deleted.
CREATE TABLE IF NOT EXISTS "Passenger" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "user_id" INTEGER NOT NULL REFERENCES "User" ("id") ON DELETE CASCADE, "name" TEXT NOT NULL,
  "passport" TEXT NOT NULL, "nationality" TEXT NOT NULL, "gender" TEXT NOT NULL, "birth" TEXT NOT NULL, "expiration" TEXT NOT NULL, "email" TEXT NOT NULL, "mobile" TEXT NOT NULL,
  "passenger_type" TEXT NOT NULL, UNIQUE ("user_id", "passport"));
CREATE TABLE IF NOT EXISTS "Train" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "number" TEXT NOT NULL, "date" TEXT NOT NULL, "from_city" TEXT NOT NULL, "to_city" TEXT NOT NULL,
  "from_station" TEXT NOT NULL, "to_station" TEXT NOT NULL, "departure" TEXT NOT NULL, "arrival" TEXT NOT NULL, "duration" INTEGER NOT NULL, "seats" TEXT NOT NULL,
  "refund_deadline" TEXT, UNIQUE ("number", "date"));
CREATE TABLE IF NOT EXISTS "Plan" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "date" TEXT NOT NULL, "from_city" TEXT NOT NULL, "to_city" TEXT NOT NULL, "data" TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS "Orders" ("id" INTEGER PRIMARY KEY AUTOINCREMENT, "user_id" INTEGER NOT NULL REFERENCES "User" ("id"), "train_id" INTEGER NOT NULL REFERENCES "Train" ("id"),
  "passengers" TEXT NOT NULL, "total" REAL NOT NULL, "status" TEXT NOT NULL, "booked_on" TEXT NOT NULL, "deadline" INTEGER);
