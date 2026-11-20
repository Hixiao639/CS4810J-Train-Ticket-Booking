import type { UiTriggerContext } from "../ui-runtime";
import { updateNote } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const selection = Array.isArray(context.data["noteLabels.selection"]) ? context.data["noteLabels.selection"] : [];
  const target = String(context.data["noteLabels.target"] ?? "");
  context.update({ "noteLabels.open": false });
  if (target) await updateNote(context, target, { labels: selection });
  else context.update({ "editor.labels": selection });
}
