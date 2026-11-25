// Server calls. Document saves carry a monotonically increasing revision so the server keeps
// the newest state even when a view-only save and an edit race; keepalive lets a save that was
// started just before a reload or navigation still reach the server.
import { get, post, put } from "./http";
import type { Doc } from "./model";

export type WorkbookSummary = { id: string; name: string; updatedAt: string };
export type Workbook = WorkbookSummary & { doc: Doc };

let counter = 0;
const nextRev = () => Date.now() * 1000 + (counter++ % 1000);

export const listWorkbooks = () => get<{ workbooks: WorkbookSummary[] }>("/api/workbooks");
export const createWorkbook = (name: string) => post<{ id: string }>("/api/workbooks", { name });
export const importWorkbook = (fileName: string, text: string) => post<{ id: string }>("/api/workbooks/import", { fileName, text });
export const loadWorkbook = (id: string) => get<Workbook>(`/api/workbooks/${id}`);
export const renameWorkbook = (id: string, name: string) => put<{ name: string; updatedAt: string }>(`/api/workbooks/${id}/name`, { name });

export async function saveDoc(id: string, doc: Doc, touch: boolean): Promise<{ ok: boolean; updatedAt?: string; error?: string }> {
  const body = JSON.stringify({ doc, touch, rev: nextRev() });
  try {
    const response = await fetch(`/api/workbooks/${id}`, {
      method: "PUT", headers: { "content-type": "application/json" }, body, keepalive: body.length < 60000,
    });
    const data = await response.json().catch(() => ({}));
    return response.ok ? { ok: true, updatedAt: data.updatedAt } : { ok: false, error: data.error || "The workbook could not be saved" };
  } catch {
    return { ok: false, error: "The workbook could not be saved" };
  }
}
