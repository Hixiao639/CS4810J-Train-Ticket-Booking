import type { UiTriggerContext } from "../ui-runtime";
import { runSearch } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "filter.nonstop": false, "filter.airline": "", "results.sort": "" });
  await runSearch(context);
}
