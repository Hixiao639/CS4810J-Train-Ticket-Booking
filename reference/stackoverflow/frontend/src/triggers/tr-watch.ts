import type { UiTriggerContext } from "../ui-runtime";
import { loadSidebar } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const tag = context.data.tag as { name: string; watched: boolean } | null;
  if (!tag) return;
  const response = await context.api("API-tag-watch", { params: { name: tag.name }, body: { watch: !tag.watched } });
  if (response.status === 200) context.update({ tag: { ...tag, watched: !tag.watched } });
  await loadSidebar(context);
}
