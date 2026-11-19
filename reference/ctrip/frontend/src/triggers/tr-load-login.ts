import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "login.mode": "password", "login.sent": false, "login.error": "", "login.account": "", "login.password": "", "login.mobile": "", "login.code": "", "login.agree": false });
}
