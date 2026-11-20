import type { UiTriggerContext } from "../ui-runtime";
import { refreshNotes, refreshLabels } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const name = String(context.data["labelManager.draft"] ?? "").trim();
  if (!name) return;
  const response = await context.api("API-rename-label", { params: { id: String(context.input.value ?? "") }, body: { name } });
  if (response.status === 200) {
    context.update({ "labelManager.draft": "" });
    await Promise.all([refreshLabels(context), refreshNotes(context)]);
  }
}
