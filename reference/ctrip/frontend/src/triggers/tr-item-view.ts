import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  context.navigate("address", { addressId: String(context.input.value ?? "") });
}
