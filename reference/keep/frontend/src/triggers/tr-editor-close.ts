import type { UiTriggerContext } from "../ui-runtime";
import { refreshNotes, updateNote } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.data["editor.id"] ?? "");
  const draft = {
    title: String(context.data["editor.title"] ?? ""), content: String(context.data["editor.content"] ?? ""),
    pinned: context.data["editor.pinned"] === true, color: String(context.data["editor.color"] ?? "Default"),
    labels: Array.isArray(context.data["editor.labels"]) ? context.data["editor.labels"] : [],
  };
  if (id) await updateNote(context, id, draft);
  else if (draft.title.trim() || draft.content.trim()) {
    const response = await context.api("API-create-note", { body: draft });
    if (response.status === 201) await refreshNotes(context);
  }
  context.update({ "editor.open": false, "editor.palette": false, "editor.id": "" });
}
