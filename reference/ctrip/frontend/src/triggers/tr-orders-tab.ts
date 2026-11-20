import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.update({ "orders.tab": String(context.input.value ?? "All orders") });
}
