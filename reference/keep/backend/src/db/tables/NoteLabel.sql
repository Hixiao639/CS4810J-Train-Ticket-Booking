CREATE TABLE IF NOT EXISTS "NoteLabel" (
    "note_id" INTEGER NOT NULL REFERENCES "Note" ("id") ON DELETE CASCADE,
    "label_id" INTEGER NOT NULL REFERENCES "Label" ("id") ON DELETE CASCADE,
    PRIMARY KEY ("note_id", "label_id")
);
