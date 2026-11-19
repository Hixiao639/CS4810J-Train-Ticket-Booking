import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, flash } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-session-login", { body: { account: field(context, "login.account"), password: field(context, "login.password") } });
  if (response.status !== 200) { context.update({ "login.error": errorOf(response.body) }); return; }
  context.update({ user: (response.body as { user: unknown }).user, "login.error": "", "login.account": "", "login.password": "", ...flash("Login successful") });
  context.navigate("home");
}
