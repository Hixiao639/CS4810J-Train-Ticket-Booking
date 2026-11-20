import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  const response = await context.api("API-favorite-list");
  if (response.status === 200) context.update({ favorites: (response.body as { favorites: unknown[] }).favorites });
}
