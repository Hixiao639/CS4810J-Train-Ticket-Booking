import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.navigate("booking", { flightId: String(context.input.value ?? "") });
}
