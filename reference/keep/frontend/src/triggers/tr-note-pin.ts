import type { UiTriggerContext } from "../ui-runtime";
import { updateNote, findNote, closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const note = findNote(context, context.input.value);
  context.update(closePopovers);
  if (note) await updateNote(context, note.id, { pinned: !note.pinned });
}
