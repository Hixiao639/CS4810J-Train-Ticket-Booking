import type { UiTriggerContext } from "../ui-runtime";
import { errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const order = context.data.order as { number: string } | null;
  if (!order) return;
  const response = await context.api("API-order-cancel", { params: { number: order.number } });
  context.update({ "order.confirm": false });
  if (response.status === 200) context.update({ order: (response.body as { order: unknown }).order });
  else context.update({ "order.error": errorOf(response.body) });
}
