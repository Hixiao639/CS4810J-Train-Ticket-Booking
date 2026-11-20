import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, loadSidebar, loadFeed } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.open": false, "filter.panel": false, "filter.dialog": false });
  await Promise.all([loadSession(context), loadSidebar(context), loadFeed(context)]);
}
