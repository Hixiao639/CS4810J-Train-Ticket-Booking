import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-session-login", { body: { account: field(context, "quick.account"), password: field(context, "quick.password") } });
  if (response.status !== 200) { context.update({ "quick.error": errorOf(response.body) }); return; }
  context.update({ user: (response.body as { user: unknown }).user, "quick.open": false, flash: "Login successful" });
}
