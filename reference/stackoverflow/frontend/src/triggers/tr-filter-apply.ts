import type { UiTriggerContext } from "../ui-runtime";
import { loadFeed, field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const sort = field(context, "filter.sort") || "newest";
  context.update({ "feed.filter": { unanswered: context.data["filter.unanswered"] === true, sort, tags: field(context, "filter.tags") }, "feed.order": sort, "filter.panel": false });
  await loadFeed(context);
}
