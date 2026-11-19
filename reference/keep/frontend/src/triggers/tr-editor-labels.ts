import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const selection = Array.isArray(context.data["editor.labels"]) ? context.data["editor.labels"] : [];
  context.update({ "noteLabels.open": true, "noteLabels.target": "", "noteLabels.selection": [...selection], "editor.palette": false });
}
