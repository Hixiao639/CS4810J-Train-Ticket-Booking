import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "product.zoom": context.trigger.source === "UI-zoom" });
}
