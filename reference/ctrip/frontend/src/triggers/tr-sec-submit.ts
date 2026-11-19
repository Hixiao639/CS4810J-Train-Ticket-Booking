import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const kind = String(context.input.value ?? "");
  if (kind === "password") {
    const response = await context.api("API-password-change", { body: { current: field(context, "sec.current"), next: field(context, "sec.new"), confirm: field(context, "sec.confirm") } });
    if (response.status !== 200) { context.update({ "sec.error": errorOf(response.body) }); return; }
    context.update({ "sec.stage": "done", "sec.error": "", user: null });
  } else if (kind === "phone") {
    const response = await context.api("API-phone-verify", { body: { password: field(context, "sec.loginPassword"), phone: field(context, "sec.phone") } });
    if (response.status !== 200) { context.update({ "sec.error": errorOf(response.body) }); return; }
    context.update({ "sec.stage": "verify", "sec.error": "", "sec.code": "" });
  } else {
    const response = await context.api("API-email-verify", { body: { code: field(context, "sec.code") } });
    if (response.status !== 200) { context.update({ "sec.error": errorOf(response.body) }); return; }
    context.update({ "sec.stage": "verify", "sec.error": "" });
  }
}
