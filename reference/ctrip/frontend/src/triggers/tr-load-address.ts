import type { UiTriggerContext } from "../ui-runtime";
import { loadItems } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadItems(context, "addresses");
}
