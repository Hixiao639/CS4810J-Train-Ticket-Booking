import type { UiTriggerContext } from "../ui-runtime";
import { updateNote } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  context.update({ "menu.note": "" });
  if (await updateNote(context, id, { state: "trashed" })) {
    context.update({ "notice.text": "Note deleted", "notice.kind": "delete", "notice.note": id });
  }
}
