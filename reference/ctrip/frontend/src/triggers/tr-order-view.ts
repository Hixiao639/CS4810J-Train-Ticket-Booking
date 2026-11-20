import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.navigate("order", { orderNumber: String(context.input.value ?? "") });
}
