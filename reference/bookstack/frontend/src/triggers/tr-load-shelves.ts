import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  const response = await context.api("API-shelf-list");
  if (response.status === 200) context.update({ shelves: (response.body as { shelves: unknown[] }).shelves });
}
