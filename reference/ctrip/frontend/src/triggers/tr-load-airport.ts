import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "airport.tab": "Overview", "airports.letter": "C" });
}
