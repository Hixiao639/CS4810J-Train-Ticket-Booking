import type { UiTriggerContext } from "../ui-runtime";
import { field, loadOrders } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadOrders(context, { mode: field(context, "orders.mode") || "booking", start: field(context, "orders.start").trim(), end: field(context, "orders.end").trim(), keyword: field(context, "orders.keyword").trim() });
}
