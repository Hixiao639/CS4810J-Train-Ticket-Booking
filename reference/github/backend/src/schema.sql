CREATE TABLE IF NOT EXISTS "User" ("id" INTEGER PRIMARY KEY, "username" TEXT NOT NULL UNIQUE, "email" TEXT NOT NULL UNIQUE, "password" TEXT NOT NULL, "created_at" TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS "Session" ("token" TEXT PRIMARY KEY, "user_id" INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS "Org" ("id" INTEGER PRIMARY KEY, "login" TEXT NOT NULL UNIQUE, "display_name" TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS "OrgMember" ("org_id" INTEGER NOT NULL, "user_id" INTEGER NOT NULL, "role" TEXT NOT NULL, PRIMARY KEY ("org_id", "user_id"));
CREATE TABLE IF NOT EXISTS "Team" ("id" INTEGER PRIMARY KEY, "org_id" INTEGER NOT NULL, "name" TEXT NOT NULL, "parent_id" INTEGER, UNIQUE ("org_id", "name"));
CREATE TABLE IF NOT EXISTS "TeamMember" ("team_id" INTEGER NOT NULL, "user_id" INTEGER NOT NULL, "role" TEXT NOT NULL, PRIMARY KEY ("team_id", "user_id"));
CREATE TABLE IF NOT EXISTS "Repo" ("id" INTEGER PRIMARY KEY, "owner" TEXT NOT NULL, "owner_type" TEXT NOT NULL, "name" TEXT NOT NULL, "description" TEXT NOT NULL DEFAULT '',
  "visibility" TEXT NOT NULL, "default_branch" TEXT NOT NULL, "fork_of" INTEGER, "updated_at" TEXT NOT NULL, "data" TEXT NOT NULL, UNIQUE ("owner", "name"));
CREATE TABLE IF NOT EXISTS "Access" ("repo_id" INTEGER NOT NULL, "subject_type" TEXT NOT NULL, "subject" TEXT NOT NULL, "role" TEXT NOT NULL, PRIMARY KEY ("repo_id", "subject_type", "subject"));
CREATE TABLE IF NOT EXISTS "Issue" ("id" INTEGER PRIMARY KEY, "repo_id" INTEGER NOT NULL, "number" INTEGER NOT NULL, "kind" TEXT NOT NULL, "title" TEXT NOT NULL, "body" TEXT NOT NULL DEFAULT '',
  "state" TEXT NOT NULL, "author" TEXT NOT NULL, "created_at" TEXT NOT NULL, "data" TEXT NOT NULL, UNIQUE ("repo_id", "number"));
