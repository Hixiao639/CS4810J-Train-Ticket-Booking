import type { UiTriggerContext } from "../ui-runtime";
import { loadWishlists } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "wl.dialog": "" });
  await loadWishlists(context);
}
