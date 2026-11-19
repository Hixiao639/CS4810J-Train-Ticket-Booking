import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ order: null });
  context.navigate("payment", { orderId: String(context.input.value ?? "") });
}
