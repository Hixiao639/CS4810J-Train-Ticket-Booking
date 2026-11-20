import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const target = context.trigger.source === "UI-from" ? "from" : context.trigger.source === "UI-to" ? "to" : "date";
  context.update({ picker: target, "picker.tab": "Popular", "picker.query": target === "date" ? "" : field(context, `search.${target}`) === "" ? "" : "" });
}
