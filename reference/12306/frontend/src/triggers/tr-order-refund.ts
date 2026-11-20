import type { UiTriggerContext } from "../ui-runtime";
import { array } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const order = array<{ id: number }>(context.data.orders).find(item => String(item.id) === String(context.input.value));
  context.update({ refund: context.trigger.source === "UI-order-refund" ? order ?? null : null });
}
