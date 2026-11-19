import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf, loadSession } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const sms = context.data["login.mode"] === "sms";
  const response = sms
    ? await context.api("API-sms-login", { body: { mobile: field(context, "login.mobile"), code: field(context, "login.code"), agree: context.data["login.agree"] === true } })
    : await context.api("API-session-login", { body: { account: field(context, "login.account"), password: field(context, "login.password"), agree: context.data["login.agree"] === true } });
  if (response.status !== 200) { context.update({ "login.error": errorOf(response.body) }); return; }
  context.update({ "login.error": "", flash: "", cache: {}, itemsKind: "" });
  await loadSession(context);
  context.navigate("home");
}
