import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.navigate("results", { fromCity: context.params.fromCity, toCity: context.params.toCity, travelDate: String(context.input.value ?? "") });
}
