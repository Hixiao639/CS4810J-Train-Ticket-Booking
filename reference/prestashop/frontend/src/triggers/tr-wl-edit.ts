import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const wishlists = Array.isArray(context.data.wishlists) ? context.data.wishlists as { id: number; name: string }[] : [];
  const wishlist = wishlists.find(item => String(item.id) === String(context.input.value));
  if (wishlist) context.update({ "wl.dialog": "edit", "wl.name": wishlist.name, "wl.editId": String(wishlist.id) });
}
