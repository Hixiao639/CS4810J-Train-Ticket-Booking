import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "city.target": context.trigger.source === "UI-origin" ? "origin" : "destination", "city.group": "Popular", "calendar.target": "" });
}
