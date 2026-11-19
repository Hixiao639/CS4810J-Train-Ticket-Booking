import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ flash: "", "reg.stage": "agreement", "reg.sent": false, "reg.error": "", "reg.mobile": "", "reg.code": "", "reg.password": "", "reg.confirm": "" });
}
