import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.navigate("payment", { orderNumber: String(context.input.value ?? "") });
}
