import type { UiTriggerContext } from "../ui-runtime";
import { field, loadItems } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadItems(context, context.params.kind, field(context, "list.search").trim());
}
