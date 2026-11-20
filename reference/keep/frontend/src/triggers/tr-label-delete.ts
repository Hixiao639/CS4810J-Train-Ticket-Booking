import type { UiTriggerContext } from "../ui-runtime";
import { refreshNotes, refreshLabels } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-delete-label", { params: { id: String(context.input.value ?? "") } });
  if (response.status === 200) await Promise.all([refreshLabels(context), refreshNotes(context)]);
}
