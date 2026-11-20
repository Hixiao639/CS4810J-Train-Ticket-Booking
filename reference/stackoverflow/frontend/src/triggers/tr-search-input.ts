import type { UiTriggerContext } from "../ui-runtime";
import { field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const query = String(context.input.value ?? "").trim();
  if (!query) { context.update({ "search.suggestions": [] }); return; }
  const response = await context.api("API-search", { query: { q: query } });
  if (response.status === 200 && field(context, "search.text").trim() === query) context.update({ "search.suggestions": (response.body as { results: unknown[] }).results.slice(0, 5), "search.open": true });
}
