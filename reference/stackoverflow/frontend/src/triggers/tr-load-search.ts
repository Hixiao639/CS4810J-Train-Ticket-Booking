import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, loadSidebar } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.open": false, q: context.params.q });
  await Promise.all([loadSession(context), loadSidebar(context)]);
  const response = await context.api("API-search", { query: { q: context.params.q } });
  if (response.status === 200) context.update({ "search.results": (response.body as { results: unknown[] }).results });
}
