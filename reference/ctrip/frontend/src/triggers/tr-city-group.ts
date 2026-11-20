import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "city.group": String(context.input.value ?? "Popular") });
}
