import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-send-code", { body: { target: field(context, "login.mobile"), purpose: "login" } });
  if (response.status !== 200) { context.update({ "login.error": errorOf(response.body) }); return; }
  context.update({ "login.sent": true, "login.error": "" });
}
