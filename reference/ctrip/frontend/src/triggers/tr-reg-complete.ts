import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-register", { body: { mobile: field(context, "reg.mobile"), code: field(context, "reg.code"), password: field(context, "reg.password"), confirm: field(context, "reg.confirm") } });
  if (response.status !== 201) { context.update({ "reg.error": errorOf(response.body) }); return; }
  context.update({ "reg.error": "" });
  context.navigate("login");
  context.update({ flash: "Registration successful. Log in with your new account." });
}
