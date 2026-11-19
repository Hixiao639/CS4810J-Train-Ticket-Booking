import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "co.step": String(context.input.value ?? "addresses"), "co.error": "" });
}
