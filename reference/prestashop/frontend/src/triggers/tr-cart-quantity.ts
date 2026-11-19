import type { UiTriggerContext } from "../ui-runtime";
import { errorOf, loadCart } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const quantity = Math.floor(Number(context.input.value));
  if (!context.input.item || !Number.isFinite(quantity) || quantity < 1) return;
  const response = await context.api("API-cart-update", { params: { id: context.input.item }, body: { quantity } });
  if (response.status === 200) context.update({ cart: (response.body as { cart: unknown }).cart, "cart.error": "" });
  else { context.update({ "cart.error": errorOf(response.body) }); await loadCart(context); }
}
