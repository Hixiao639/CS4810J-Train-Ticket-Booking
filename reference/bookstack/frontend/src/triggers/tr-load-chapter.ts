import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ chapter: null });
  await loadSession(context);
  const response = await context.api("API-chapter-get", { params: { id: context.params.chapterId }, query: { record: "1" } });
  if (response.status === 200) context.update({ chapter: (response.body as { chapter: unknown }).chapter });
}
