import type { UiTriggerContext } from "../ui-runtime";
import { loadFares } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "city.target": "", "calendar.target": "", "search.error": "" });
  await loadFares(context);
}
