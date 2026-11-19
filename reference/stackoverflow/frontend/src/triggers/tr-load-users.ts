import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.open": false });
  await loadSession(context);
  const response = await context.api("API-user-list");
  if (response.status === 200) context.update({ users: (response.body as { users: unknown[] }).users });
}
