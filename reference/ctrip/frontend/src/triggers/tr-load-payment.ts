import type { UiTriggerContext } from "../ui-runtime";
import { loadOrder } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ order: null, "payment.error": "", "pay.method": "" });
  await loadOrder(context, context.params.orderNumber);
}
