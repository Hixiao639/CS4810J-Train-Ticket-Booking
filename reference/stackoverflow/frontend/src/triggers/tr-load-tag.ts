import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, loadSidebar, loadFeed } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.open": false, tag: null });
  await Promise.all([loadSession(context), loadSidebar(context), loadFeed(context)]);
  const response = await context.api("API-tag-get", { params: { name: context.params.tagName } });
  if (response.status === 200) context.update({ tag: (response.body as { tag: unknown }).tag });
}
