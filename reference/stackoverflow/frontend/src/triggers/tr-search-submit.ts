import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const query = field(context, "search.text").trim();
  if (!query) return;
  context.update({ "search.open": false });
  context.navigate("search", { q: query });
}
