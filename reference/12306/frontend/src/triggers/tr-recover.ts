import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, flash } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const verified = context.data["recover.verified"] === true;
  const body: Record<string, unknown> = { email: field(context, "rec.email"), passport: field(context, "rec.passport") };
  if (verified) { body.password = field(context, "rec.password"); body.confirm = field(context, "rec.confirm"); }
  const response = await context.api("API-recover", { body });
  if (response.status !== 200) { context.update({ "recover.error": errorOf(response.body) }); return; }
  if (!verified) { context.update({ "recover.verified": true, "recover.error": "" }); return; }
  context.update({ "recover.error": "", "recover.verified": false, ...flash("Password reset successfully.") });
  context.navigate("login");
}
