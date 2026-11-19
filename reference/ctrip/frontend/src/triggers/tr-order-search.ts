import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-order-list", { query: { number: field(context, "orders.number").trim() } });
  if (response.status === 200) context.update({ orders: (response.body as { orders: unknown[] }).orders, "orders.tab": "All orders" });
}
