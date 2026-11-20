import type { UiTriggerContext } from "../ui-runtime";
import { runSearch } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const [origin, destination, date] = String(context.input.value ?? "").split("|");
  context.update({ "search.origin": origin, "search.destination": destination, "search.date": date });
  await runSearch(context);
}
