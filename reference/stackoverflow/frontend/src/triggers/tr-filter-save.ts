import type { UiTriggerContext } from "../ui-runtime";
import { loadSidebar, loadFeed, field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const criteria = { unanswered: context.data["filter.unanswered"] === true, sort: field(context, "filter.sort") || "newest", tags: field(context, "filter.tags") };
  const response = await context.api("API-filter-save", { body: { ...criteria, title: field(context, "filter.title") } });
  if (response.status !== 201) return;
  context.update({ "feed.filter": criteria, "feed.order": criteria.sort, "filter.dialog": false, "filter.panel": false });
  await Promise.all([loadSidebar(context), loadFeed(context)]);
}
