import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "co.termsOpen": context.data["co.termsOpen"] !== true });
}
