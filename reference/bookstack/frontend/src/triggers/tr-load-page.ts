import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ pageItem: null });
  await loadSession(context);
  const response = await context.api("API-page-get", { params: { id: context.params.pageId }, query: { record: "1" } });
  if (response.status === 200) context.update({ pageItem: (response.body as { page: unknown }).page });
}
