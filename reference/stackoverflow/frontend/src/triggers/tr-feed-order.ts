import type { UiTriggerContext } from "../ui-runtime";
import { loadFeed } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "feed.order": String(context.input.value ?? "newest") });
  await loadFeed(context);
}
