import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "cancel.order": context.trigger.source === "UI-order-cancel" ? String(context.input.value ?? "") : "" });
}
