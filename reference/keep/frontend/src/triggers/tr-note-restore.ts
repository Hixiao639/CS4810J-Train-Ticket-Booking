import type { UiTriggerContext } from "../ui-runtime";
import { updateNote } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.input.value ?? "");
  if (await updateNote(context, id, { state: "active" })) {
    context.update({ "notice.text": "Note restored", "notice.kind": "", "notice.note": "" });
  }
}
