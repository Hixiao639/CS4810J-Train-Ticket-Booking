import type { UiTriggerContext } from "../ui-runtime";
import { loadSession, field, errorsOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const id = context.params.userId;
  const body = Object.fromEntries(["name", "fullName", "location", "title", "about", "website", "x", "github"].map(key => [key, field(context, `profileEdit.${key}`)]));
  const response = await context.api("API-user-update", { params: { id }, body });
  if (response.status !== 200) { context.update({ "profileEdit.error": errorsOf(response.body).form ?? "" }); return; }
  context.update({ "profileEdit.for": "", "profile.notice": "Your profile was saved successfully." });
  await loadSession(context);
  context.navigate("user", { userId: id });
}
