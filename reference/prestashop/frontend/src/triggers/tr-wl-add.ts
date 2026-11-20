import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const wishlist = context.data.wishlist as { products: { id: number; name: string; combinations: { size: string; color: string; price: number }[] }[] } | null;
  const product = wishlist?.products.find(item => String(item.id) === String(context.input.value));
  if (!product) return;
  const response = await context.api("API-cart-add", { body: { productId: product.id, quantity: 1 } });
  if (response.status === 201) context.update({ cart: (response.body as { cart: unknown }).cart, added: { name: product.name, quantity: 1, size: product.combinations[0].size, color: product.combinations[0].color, price: product.combinations[0].price } });
}
