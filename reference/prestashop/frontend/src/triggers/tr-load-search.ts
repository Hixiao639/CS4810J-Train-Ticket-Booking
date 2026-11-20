import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ q: context.params.q, "search.results": [] });
  const response = await context.api("API-search", { query: { q: context.params.q } });
  if (response.status === 200) context.update({ "search.results": (response.body as { products: unknown[] }).products });
}
