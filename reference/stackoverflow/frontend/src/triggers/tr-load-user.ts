import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.open": false, "profile.tab": "Summary", profile: null });
  await loadSession(context);
  const response = await context.api("API-user-get", { params: { id: context.params.userId } });
  if (response.status === 200) context.update({ profile: (response.body as { profile: unknown }).profile });
}
