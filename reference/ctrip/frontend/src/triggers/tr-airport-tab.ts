import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "airport.tab": String(context.input.value ?? "Overview") });
}
