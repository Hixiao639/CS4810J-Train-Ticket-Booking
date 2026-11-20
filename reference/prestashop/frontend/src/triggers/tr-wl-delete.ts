import type { UiTriggerContext } from "../ui-runtime";
import { loadWishlists, confirmed } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  if (!confirmed("Are you sure you want to delete this wishlist?")) return;
  const response = await context.api("API-wishlist-delete", { params: { id: String(context.input.value ?? "") } });
  if (response.status === 200) await loadWishlists(context);
}
