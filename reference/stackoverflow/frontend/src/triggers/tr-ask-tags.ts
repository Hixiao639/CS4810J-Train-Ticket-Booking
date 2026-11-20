import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-tag-suggest", { query: { q: String(context.input.value ?? "") } });
  if (response.status === 200) context.update({ "ask.suggestions": (response.body as { suggestions: string[] }).suggestions });
}
