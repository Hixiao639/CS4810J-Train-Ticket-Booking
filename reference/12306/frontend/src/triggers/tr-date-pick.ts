import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "search.date": String(context.input.value ?? ""), picker: "" });
}
