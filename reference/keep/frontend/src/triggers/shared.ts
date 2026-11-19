import type { UiTriggerContext } from "../ui-runtime";

type Note = { id: number; title: string; content: string; pinned: boolean; color: string; state: string; labels: string[] };

export const notes = (context: UiTriggerContext) => (Array.isArray(context.data.notes) ? context.data.notes as Note[] : []);
export const findNote = (context: UiTriggerContext, id: unknown) => notes(context).find(note => String(note.id) === String(id));

export async function refreshNotes(context: UiTriggerContext) {
  const response = await context.api("API-list-notes");
  if (response.status === 200) context.update({ notes: (response.body as { notes: Note[] }).notes });
}

export async function refreshLabels(context: UiTriggerContext) {
  const response = await context.api("API-list-labels");
  if (response.status === 200) context.update({ labels: (response.body as { labels: unknown[] }).labels });
}

export async function updateNote(context: UiTriggerContext, id: unknown, body: Record<string, unknown>) {
  const response = await context.api("API-update-note", { params: { id: String(id) }, body });
  if (response.status === 200) await refreshNotes(context);
  return response.status === 200;
}

// Popovers close whenever another note action starts.
export const closePopovers = { "menu.note": "", "palette.note": "", "settings.menu": false };
