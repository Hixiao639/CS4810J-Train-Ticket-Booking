import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, loadProfile } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-profile-update", { body: { nickname: field(context, "pf.nickname"), realName: field(context, "pf.real"), gender: field(context, "pf.gender") || "Male", birthDate: field(context, "pf.birth") } });
  if (response.status !== 200) { context.update({ "profile.error": errorOf(response.body) }); return; }
  context.update({ "profile.editing": false });
  await loadProfile(context);
}
