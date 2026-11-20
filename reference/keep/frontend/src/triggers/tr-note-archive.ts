import type { UiTriggerContext } from "../ui-runtime";
import { updateNote, closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  context.update(closePopovers);
  if (await updateNote(context, id, { state: "archived" })) {
    context.update({ "notice.text": "Note archived", "notice.kind": "archive", "notice.note": id });
  }
}
