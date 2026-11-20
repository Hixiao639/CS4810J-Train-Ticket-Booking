import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ picker: context.trigger.source === "UI-from" ? "from" : "to", "picker.query": String(context.input.value ?? "") });
}
