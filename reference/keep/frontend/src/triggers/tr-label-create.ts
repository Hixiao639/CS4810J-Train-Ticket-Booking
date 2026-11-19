import type { UiTriggerContext } from "../ui-runtime";
import { refreshLabels } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const name = String(context.data["labelManager.new"] ?? "").trim();
  if (!name) return;
  const response = await context.api("API-create-label", { body: { name } });
  if (response.status === 201) {
    context.update({ "labelManager.new": "" });
    await refreshLabels(context);
  }
}
