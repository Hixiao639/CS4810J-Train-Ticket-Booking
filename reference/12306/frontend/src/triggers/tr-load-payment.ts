import type { UiTriggerContext } from "../ui-runtime";
import { requireUser } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ order: null, "payment.error": "" });
  if (!(await requireUser(context))) return;
  const response = await context.api("API-order-get", { params: { id: context.params.orderId } });
  if (response.status === 200) context.update({ order: (response.body as { order: unknown }).order });
}
