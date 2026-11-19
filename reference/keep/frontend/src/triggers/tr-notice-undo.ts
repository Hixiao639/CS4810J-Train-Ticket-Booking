import type { UiTriggerContext } from "../ui-runtime";
import { updateNote } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = String(context.data["notice.note"] ?? "");
  if (id && await updateNote(context, id, { state: "active" })) {
    context.update({ "notice.text": "Action undone", "notice.kind": "", "notice.note": "" });
  }
}
