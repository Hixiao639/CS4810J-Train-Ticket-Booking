import type { UiTriggerContext } from "../ui-runtime";
import { findNote, closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const note = findNote(context, context.input.value);
  if (!note) return;
  context.update({ ...closePopovers, "editor.open": true, "editor.id": String(note.id), "editor.title": note.title, "editor.content": note.content,
    "editor.pinned": note.pinned, "editor.color": note.color, "editor.labels": note.labels, "editor.palette": false });
}
