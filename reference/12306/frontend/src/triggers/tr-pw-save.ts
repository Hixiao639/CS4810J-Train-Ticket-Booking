import type { UiTriggerContext } from "../ui-runtime";
import { field, errorOf } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const response = await context.api("API-profile-password", { body: { current: field(context, "pw.current"), next: field(context, "pw.new"), confirm: field(context, "pw.confirm") } });
  if (response.status !== 200) { context.update({ "pw.error": errorOf(response.body), flash: "" }); return; }
  context.update({ "pw.error": "", "pw.current": "", "pw.new": "", "pw.confirm": "", flash: "Password changed successfully." });
}
