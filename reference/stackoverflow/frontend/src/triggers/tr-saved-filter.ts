import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const filters = ((context.data.sidebar ?? {}) as { filters?: { id: number; unanswered: number; sort: string; tags: string }[] }).filters ?? [];
  const filter = filters.find(item => String(item.id) === String(context.input.value));
  if (!filter) return;
  const criteria = { unanswered: filter.unanswered === 1, sort: filter.sort, tags: filter.tags };
  context.update({ "feed.filter": criteria, "feed.order": filter.sort, "filter.unanswered": criteria.unanswered, "filter.sort": filter.sort, "filter.tags": filter.tags, "filter.panel": false });
  context.navigate("questions");
}
