import type { UiTriggerContext } from "../ui-runtime";
import { loadOrder } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ order: null, "order.rules": false, "order.confirm": false, "order.error": "" });
  await loadOrder(context, context.params.orderNumber);
}
