import type { UiTriggerContext } from "../ui-runtime";
import { errorOf, field } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-session-login", { body: {
    email: field(context, "login.email"), password: field(context, "login.password"), remember: context.data["login.remember"] === true,
  } });
  if (response.status !== 200) { context.update({ "login.error": errorOf(response.body) }); return; }
  context.update({ user: (response.body as { user: unknown }).user, "login.error": "", "login.password": "" });
  context.navigate("home");
}
