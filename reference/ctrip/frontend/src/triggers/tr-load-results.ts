import type { UiTriggerContext } from "../ui-runtime";
import { loadFares, runSearch } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "city.target": "", "calendar.target": "" });
  if (!Array.isArray(context.data.flights)) await runSearch(context);
  else await loadFares(context);
}
