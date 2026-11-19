import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-order-list");
  if (response.status === 200) context.update({ orders: (response.body as { orders: unknown[] }).orders });
}
