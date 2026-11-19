import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "calendar.target": context.trigger.source === "UI-date" ? "departure" : "return", "city.target": "" });
}
