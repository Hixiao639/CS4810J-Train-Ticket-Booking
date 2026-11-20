import type { UiTriggerContext } from "../ui-runtime";
import { errorOf, loadOrders } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const order = context.data.refund as { id: number } | null;
  if (!order) return;
  const response = await context.api("API-order-refund", { params: { id: String(order.id) } });
  if (response.status !== 200) { context.update({ "orders.error": errorOf(response.body) }); return; }
  context.update({ refund: null, flash: "Refund successful", "refund.done": true, "refund.keep": true, "flash.keep": true });
  await loadOrders(context);
}
