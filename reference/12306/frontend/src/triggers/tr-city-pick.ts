import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const target = field(context, "picker");
  if (target === "from" || target === "to") context.update({ [`search.${target}`]: String(context.input.value ?? ""), picker: "", "picker.query": "" });
}
