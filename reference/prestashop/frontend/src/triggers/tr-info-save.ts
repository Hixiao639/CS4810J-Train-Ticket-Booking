import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-customer-update", { body: { email: field(context, "info.email"), currentPassword: field(context, "info.current"), newPassword: field(context, "info.next") } });
  if (response.status !== 200) { context.update({ "info.error": errorOf(response.body), "info.notice": "" }); return; }
  const updated = (response.body as { user: { email: string } }).user;
  context.update({ user: updated, "info.email": updated.email, "info.current": "", "info.next": "", "info.error": "", "info.notice": "Information successfully updated." });
}
