import type { UiTriggerContext } from "../ui-runtime";
import { refreshNotes, refreshLabels, closePopovers } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ ...closePopovers, "editor.open": false, "noteLabels.open": false, "search.focused": false });
  await Promise.all([refreshNotes(context), refreshLabels(context)]);
}
