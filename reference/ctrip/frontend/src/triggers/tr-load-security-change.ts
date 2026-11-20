import type { UiTriggerContext } from "../ui-runtime";
import { loadProfile } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "sec.stage": "", "sec.error": "", "sec.current": "", "sec.new": "", "sec.confirm": "", "sec.loginPassword": "", "sec.phone": "", "sec.code": "", "sec.newEmail": "" });
  await loadProfile(context);
}
