import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "mobile.new": "", "mobile.password": "", "mobile.error": "" });
}
