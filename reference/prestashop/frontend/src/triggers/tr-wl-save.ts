import type { UiTriggerContext } from "../ui-runtime";
import { field, loadWishlists } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = field(context, "wl.editId"), name = field(context, "wl.name");
  const response = context.data["wl.dialog"] === "edit" ? await context.api("API-wishlist-rename", { params: { id }, body: { name } }) : await context.api("API-wishlist-create", { body: { name } });
  if (response.status !== 200 && response.status !== 201) return;
  context.update({ "wl.dialog": "", "wl.name": "", "wl.editId": "" });
  await loadWishlists(context);
}
