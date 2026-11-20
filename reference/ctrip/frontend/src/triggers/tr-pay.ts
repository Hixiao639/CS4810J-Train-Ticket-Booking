import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const order = context.data.order as { number: string } | null;
  if (!order) return;
  const response = await context.api("API-order-pay", { params: { number: order.number }, body: { method: field(context, "pay.method") } });
  if (response.status !== 200) { context.update({ "payment.error": errorOf(response.body) }); return; }
  context.update({ order: (response.body as { order: unknown }).order, "payment.error": "" });
}
