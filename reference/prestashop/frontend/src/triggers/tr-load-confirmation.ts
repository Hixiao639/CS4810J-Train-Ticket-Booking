import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ order: null });
  const response = await context.api("API-order-get", { params: { reference: context.params.reference } });
  if (response.status === 200) context.update({ order: (response.body as { order: unknown }).order });
}
