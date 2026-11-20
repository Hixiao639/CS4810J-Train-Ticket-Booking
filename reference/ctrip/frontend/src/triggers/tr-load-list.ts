import type { UiTriggerContext } from "../ui-runtime";
import { loadItems } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "form.mode": "", confirm: null, "list.selected": [], "list.search": "", "form.error": "" });
  await loadItems(context, context.params.kind);
}
