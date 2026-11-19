import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-send-code", { body: { target: field(context, "reg.mobile"), purpose: "register" } });
  if (response.status !== 200) { context.update({ "reg.error": errorOf(response.body) }); return; }
  context.update({ "reg.sent": true, "reg.error": "" });
}
