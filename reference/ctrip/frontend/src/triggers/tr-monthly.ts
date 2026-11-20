import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "monthly.open": context.trigger.source === "UI-monthly" });
}
