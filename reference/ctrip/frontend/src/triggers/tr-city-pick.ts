import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const target = field(context, "city.target");
  if (target) context.update({ [`search.${target}`]: String(context.input.value ?? ""), "city.target": "" });
}
