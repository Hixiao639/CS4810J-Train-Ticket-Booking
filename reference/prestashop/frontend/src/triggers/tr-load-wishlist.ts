import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ wishlist: null });
  const response = await context.api("API-wishlist-get", { params: { id: context.params.wishlistId } });
  if (response.status === 200) context.update({ wishlist: (response.body as { wishlist: unknown }).wishlist });
}
