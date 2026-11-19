import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const value = String(context.input.value ?? "All");
  context.update({ "filter.type": context.input.checked ? value : "All" });
}
