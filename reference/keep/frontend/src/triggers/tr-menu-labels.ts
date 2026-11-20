import type { UiTriggerContext } from "../ui-runtime";
import { findNote } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const note = findNote(context, context.input.value);
  context.update({ "menu.note": "" });
  if (note) context.update({ "noteLabels.open": true, "noteLabels.target": String(note.id), "noteLabels.selection": [...note.labels] });
}
