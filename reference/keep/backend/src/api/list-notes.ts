import type Database from "better-sqlite3";
import type { ApiRequest, ApiResponse } from "./types.js";
import { readNotes } from "./note-records.js";

// Every note with its state; views (Notes, labels, Archived, Trash, search) filter on the client.
export async function handle(_request: ApiRequest, connection: Database.Database): Promise<ApiResponse> {
  return { status: 200, body: { notes: readNotes(connection) } };
}
