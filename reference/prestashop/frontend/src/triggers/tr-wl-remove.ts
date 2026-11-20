import type { UiTriggerContext } from "../ui-runtime";
import { confirmed } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!confirmed("Remove this product from the wishlist?")) return;
  const response = await context.api("API-wishlist-remove-item", { params: { id: context.params.wishlistId, productId: String(context.input.value ?? "") } });
  if (response.status !== 200) return;
  const wishlist = context.data.wishlist as { products: { id: number }[] } | null;
  if (wishlist) context.update({ wishlist: { ...wishlist, products: wishlist.products.filter(item => String(item.id) !== String(context.input.value)) } });
}
