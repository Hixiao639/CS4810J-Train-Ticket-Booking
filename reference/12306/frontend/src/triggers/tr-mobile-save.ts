import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-profile-mobile", { body: { mobile: field(context, "mobile.new"), password: field(context, "mobile.password") } });
  if (response.status !== 200) { context.update({ "mobile.error": errorOf(response.body), flash: "" }); return; }
  context.update({ profile: (response.body as { profile: unknown }).profile, "mobile.error": "", "mobile.new": "", "mobile.password": "", flash: "Mobile number updated successfully." });
}
