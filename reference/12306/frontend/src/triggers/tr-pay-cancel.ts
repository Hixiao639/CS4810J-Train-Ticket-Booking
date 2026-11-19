import type { UiTriggerContext } from "../ui-runtime";
import { errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const order = context.data.order as { id: number } | null;
  if (!order) return;
  const response = await context.api("API-order-cancel", { params: { id: String(order.id) } });
  if (response.status !== 200) { context.update({ "payment.error": errorOf(response.body) }); return; }
  context.update({ order: (response.body as { order: unknown }).order, flash: "Order cancelled successfully." });
}
