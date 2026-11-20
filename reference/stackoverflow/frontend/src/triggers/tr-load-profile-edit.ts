import type { UiTriggerContext } from "../ui-runtime";
import { loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  await loadSession(context);
  if (context.data["profileEdit.for"] === context.params.userId) return;
  const response = await context.api("API-user-get", { params: { id: context.params.userId } });
  if (response.status !== 200) return;
  const profile = (response.body as { profile: Record<string, string> }).profile;
  context.update({ "profileEdit.for": context.params.userId, ...Object.fromEntries(["name", "fullName", "location", "title", "about", "website", "x", "github"].map(key => [`profileEdit.${key}`, profile[key] ?? ""])) });
}
