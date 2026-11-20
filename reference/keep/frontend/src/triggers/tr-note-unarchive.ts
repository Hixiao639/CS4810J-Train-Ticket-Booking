import type { UiTriggerContext } from "../ui-runtime";
import { updateNote, closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  context.update(closePopovers);
  if (await updateNote(context, id, { state: "active" })) {
    context.update({ "notice.text": "Note unarchived", "notice.kind": "", "notice.note": "" });
  }
}
