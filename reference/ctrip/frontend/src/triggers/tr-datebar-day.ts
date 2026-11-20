import type { UiTriggerContext } from "../ui-runtime";
import { runSearch } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.date": String(context.input.value ?? ""), "monthly.open": false });
  await runSearch(context);
}
