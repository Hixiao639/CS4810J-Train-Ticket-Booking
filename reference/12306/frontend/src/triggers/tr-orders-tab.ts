import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.navigate("orders", { orderTab: String(context.input.value ?? "uncompleted") });
}
