import type { UiTriggerContext } from "../ui-runtime";
import { errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const cart = context.data.cart as { items: { id: number; quantity: number }[] } | null;
  const item = cart?.items.find(entry => String(entry.id) === String(context.input.value));
  if (!item) return;
  const quantity = context.trigger.source === "UI-cart-inc" ? item.quantity + 1 : item.quantity - 1;
  const response = quantity < 1 ? await context.api("API-cart-remove", { params: { id: String(item.id) } }) : await context.api("API-cart-update", { params: { id: String(item.id) }, body: { quantity } });
  if (response.status === 200) context.update({ cart: (response.body as { cart: unknown }).cart, "cart.error": "" });
  else context.update({ "cart.error": errorOf(response.body) });
}
