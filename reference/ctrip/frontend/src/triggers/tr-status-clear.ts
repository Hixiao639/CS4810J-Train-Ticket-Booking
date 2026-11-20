import type { UiTriggerContext } from "../ui-runtime";
import { loadStatusHistory } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await context.api("API-status-history-clear");
  await loadStatusHistory(context);
}
