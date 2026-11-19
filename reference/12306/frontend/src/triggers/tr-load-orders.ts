import type { UiTriggerContext } from "../ui-runtime";
import { requireUser, loadOrders } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ orders: [], "orders.loaded": false, "orders.error": "", refund: null, "cancel.order": "", "orders.mode": "booking", "orders.start": "", "orders.end": "", "orders.keyword": "",
    ...(context.data["refund.keep"] === true ? { "refund.keep": false } : { "refund.done": false }) });
  if (!(await requireUser(context))) return;
  await loadOrders(context);
}
