import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.label": String(context.input.value ?? ""), "search.focused": false });
}
