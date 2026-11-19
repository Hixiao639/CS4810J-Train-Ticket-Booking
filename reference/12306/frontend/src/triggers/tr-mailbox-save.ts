import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-profile-mailbox", { body: { email: field(context, "mailbox.email"), password: field(context, "mailbox.password") } });
  if (response.status !== 200) { context.update({ "mailbox.error": errorOf(response.body) }); return; }
  context.update({ profile: (response.body as { profile: unknown }).profile, "mailbox.editing": false, "mailbox.error": "", flash: "Security mailbox updated successfully." });
}
