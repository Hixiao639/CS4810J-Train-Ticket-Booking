import type { UiTriggerContext } from "../ui-runtime";
import { field, errorsOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-signup", { body: { email: field(context, "signup.email"), password: field(context, "signup.password") } });
  if (response.status !== 201) { context.update({ "signup.errors": errorsOf(response.body) }); return; }
  context.update({ user: (response.body as { user: unknown }).user, "signup.errors": {}, "signup.password": "" });
  context.navigate("home");
}
