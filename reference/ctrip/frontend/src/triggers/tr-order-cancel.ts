import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "order.confirm": context.trigger.source === "UI-order-cancel" });
}
