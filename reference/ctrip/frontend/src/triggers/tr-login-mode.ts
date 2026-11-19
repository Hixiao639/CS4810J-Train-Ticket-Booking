import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "login.mode": String(context.input.value ?? "password"), "login.error": "", "login.agree": false });
}
