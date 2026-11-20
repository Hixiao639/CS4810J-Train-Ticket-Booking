import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-order-reorder", { params: { reference: String(context.input.value ?? "") } });
  if (response.status === 200) { context.update({ cart: (response.body as { cart: unknown }).cart }); context.navigate("cart"); }
}
