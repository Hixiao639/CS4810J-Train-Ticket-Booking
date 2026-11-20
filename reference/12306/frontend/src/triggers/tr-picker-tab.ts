import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "picker.tab": String(context.input.value ?? "Popular"), "picker.query": "" });
}
