import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const product = context.data.product as { name: string; combinations: { id: number; size: string; color: string; price: number }[] } | null;
  if (!product) return;
  const combination = product.combinations.find(item => item.size === field(context, "sel.size") && item.color === field(context, "sel.color"));
  if (!combination) { context.update({ "product.error": "This combination is not available." }); return; }
  const quantity = Math.max(1, Math.floor(Number(field(context, "sel.quantity")) || 1));
  const response = await context.api("API-cart-add", { body: { combinationId: combination.id, quantity } });
  if (response.status !== 201) { context.update({ "product.error": errorOf(response.body) }); return; }
  context.update({ cart: (response.body as { cart: unknown }).cart, "product.error": "", added: { name: product.name, quantity, size: combination.size, color: combination.color, price: combination.price } });
}
