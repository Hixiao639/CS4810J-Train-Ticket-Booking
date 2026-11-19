import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-registration-verify", { body: { mobile: field(context, "reg.mobile"), code: field(context, "reg.code") } });
  if (response.status !== 200) { context.update({ "reg.error": errorOf(response.body) }); return; }
  context.update({ "reg.stage": "password", "reg.error": "" });
}
