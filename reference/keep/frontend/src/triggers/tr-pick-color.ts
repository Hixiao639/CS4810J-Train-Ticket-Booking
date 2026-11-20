import type { UiTriggerContext } from "../ui-runtime";
import { updateNote } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const color = String(context.input.value ?? "Default");
  const target = String(context.data["palette.note"] ?? "");
  if (target) {
    context.update({ "palette.note": "" });
    await updateNote(context, target, { color });
  } else {
    context.update({ "editor.color": color, "editor.palette": false });
  }
}
