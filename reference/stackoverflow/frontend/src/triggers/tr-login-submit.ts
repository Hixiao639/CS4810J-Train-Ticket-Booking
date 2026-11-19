import type { UiTriggerContext } from "../ui-runtime";
import { field, errorsOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-session-login", { body: { email: field(context, "login.email"), password: field(context, "login.password") } });
  if (response.status !== 200) { context.update({ "login.errors": errorsOf(response.body) }); return; }
  context.update({ user: (response.body as { user: unknown }).user, "login.errors": {}, "login.password": "", "login.show": false });
  context.navigate("home");
}
