import type { UiTriggerContext } from "../ui-runtime";
import { refreshNotes } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-empty-trash");
  if (response.status === 200) await refreshNotes(context);
}
