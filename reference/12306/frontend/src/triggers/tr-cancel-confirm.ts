import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, loadOrders } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = field(context, "cancel.order");
  const response = await context.api("API-order-cancel", { params: { id } });
  context.update({ "cancel.order": "" });
  if (response.status !== 200) { context.update({ "orders.error": errorOf(response.body) }); return; }
  context.update({ flash: "Order cancelled successfully." });
  await loadOrders(context);
}
